"""Application health checks: real HTTP probes against each registered app."""
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import requests
from sqlalchemy import case, func

from ..extensions import db
from ..models import Application, ApplicationHealthCheck
from ..utils.timeutils import utcnow
from .activity_service import log_activity

log = logging.getLogger(__name__)
RETENTION = timedelta(days=14)


def build_url(app_obj) -> str:
    return app_obj.base_url.rstrip("/") + "/" + app_obj.health_path.lstrip("/")


def probe(url: str, timeout: float) -> dict:
    """Pure function (no database access) so it is safe to run in worker threads."""
    started = time.perf_counter()
    try:
        resp = requests.get(url, timeout=timeout, allow_redirects=False,
                            headers={"User-Agent": "DevOpsControlCenter/1.0 health-check"})
        elapsed = round((time.perf_counter() - started) * 1000, 1)
        ok = 200 <= resp.status_code < 400
        return {"status": "healthy" if ok else "unhealthy", "http_status": resp.status_code,
                "response_ms": elapsed, "error": None if ok else f"HTTP {resp.status_code}"}
    except requests.RequestException as exc:
        return {"status": "unhealthy", "http_status": None, "response_ms": None,
                "error": f"{exc.__class__.__name__}: {str(exc)[:150]}"}


def record_result(app_obj, result: dict) -> None:
    previous = app_obj.last_status
    now = utcnow()
    app_obj.last_status = result["status"]
    app_obj.last_http_status = result["http_status"]
    app_obj.last_response_ms = result["response_ms"]
    app_obj.last_error = result["error"]
    app_obj.last_checked_at = now
    db.session.add(ApplicationHealthCheck(
        application_id=app_obj.id, status=result["status"], http_status=result["http_status"],
        response_ms=result["response_ms"], error=result["error"], checked_at=now,
    ))
    if previous != result["status"] and previous != "unknown":
        sev = "success" if result["status"] == "healthy" else "error"
        log_activity("health", sev, f"{app_obj.name} changed from {previous} to {result['status']}.",
                     commit=False)


def check_applications(apps, timeout: float) -> list[dict]:
    """Probe several apps concurrently, then store results in the main thread."""
    real = [a for a in apps if not a.is_demo]  # demo apps point at fake URLs
    jobs = [(a, build_url(a)) for a in real]
    if jobs:
        with ThreadPoolExecutor(max_workers=min(8, len(jobs))) as pool:
            results = list(pool.map(lambda j: probe(j[1], timeout), jobs))
        for (app_obj, _), result in zip(jobs, results):
            record_result(app_obj, result)
    db.session.query(ApplicationHealthCheck).filter(
        ApplicationHealthCheck.checked_at < utcnow() - RETENTION).delete()
    db.session.commit()
    return [a.to_dict() for a in apps]


def uptime_map(hours: int = 24) -> dict[int, float]:
    """application_id -> % of successful probes in the last N hours."""
    since = utcnow() - timedelta(hours=hours)
    rows = (db.session.query(
        ApplicationHealthCheck.application_id,
        func.count(ApplicationHealthCheck.id),
        func.sum(case((ApplicationHealthCheck.status == "healthy", 1), else_=0)),
    ).filter(ApplicationHealthCheck.checked_at >= since)
        .group_by(ApplicationHealthCheck.application_id).all())
    return {app_id: round((ok or 0) / total * 100, 2) for app_id, total, ok in rows if total}


def serialize(apps) -> list[dict]:
    up = uptime_map()
    return [a.to_dict(uptime_24h=up.get(a.id)) for a in apps]
