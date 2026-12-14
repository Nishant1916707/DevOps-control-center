from datetime import timedelta

from ..models import ActivityLog, Application, Deployment, PipelineRun
from ..utils.timeutils import as_utc, utcnow
from . import docker_service, system_service
from .database_service import database_status
from .pipeline_service import is_configured as github_configured


def _deployments_block() -> dict:
    since = utcnow() - timedelta(days=6)
    days = {}
    for i in range(7):
        d = (since + timedelta(days=i)).date().isoformat()
        days[d] = {"date": d, "success": 0, "failed": 0}
    for dep in Deployment.query.filter(Deployment.created_at >= since.replace(hour=0, minute=0, second=0)).all():
        key = as_utc(dep.created_at).date().isoformat()
        if key in days and dep.status in ("success", "failed"):
            days[key][dep.status] += 1
    return {
        "success": Deployment.query.filter_by(status="success").count(),
        "failed": Deployment.query.filter_by(status="failed").count(),
        "total": Deployment.query.count(),
        "by_day": list(days.values()),
    }


def build_overview() -> dict:
    apps = Application.query.filter_by(is_active=True).all()
    app_counts = {"total": len(apps), "healthy": 0, "unhealthy": 0, "unknown": 0}
    for a in apps:
        app_counts[a.last_status] += 1

    docker = docker_service.list_containers(include_stats=False)
    system = system_service.host_metrics()
    system_service.record_snapshot(system)
    db_status = database_status()

    latest_run = PipelineRun.query.order_by(PipelineRun.run_started_at.desc().nullslast()).first()
    latest_dep = Deployment.query.order_by(Deployment.deployed_at.desc()).first()
    runs_ok = PipelineRun.query.filter_by(conclusion="success").count()
    runs_bad = PipelineRun.query.filter_by(conclusion="failure").count()
    gh = github_configured()

    components = [
        {"name": "Database", "status": "healthy" if db_status["available"] else "unhealthy",
         "detail": f"{db_status['latency_ms']} ms" if db_status["available"] else "unreachable"},
        {"name": "Docker engine", "status": "healthy" if docker["available"] else "unknown",
         "detail": f"{docker['summary']['running']} running" if docker["available"] else "not connected"},
        {"name": "GitHub Actions", "status": ("healthy" if gh else "unknown"),
         "detail": "configured" if gh else "not configured"},
        {"name": "Applications", "status": "unhealthy" if app_counts["unhealthy"] else
         ("healthy" if app_counts["healthy"] else "unknown"),
         "detail": f"{app_counts['healthy']}/{app_counts['total']} healthy"},
    ]
    return {
        "applications": app_counts,
        "docker": {"available": docker["available"], "reason": docker["reason"],
                   "running": docker["summary"]["running"], "total": docker["summary"]["total"]},
        "deployments": _deployments_block(),
        "pipelines": {"configured": gh, "success": runs_ok, "failed": runs_bad,
                      "latest": latest_run.to_dict() if latest_run else None},
        "system": {"cpu_percent": system["cpu_percent"], "memory_percent": system["memory"]["percent"],
                   "disk_percent": system["disk"]["percent"], "uptime_seconds": system["uptime_seconds"]},
        "database": {"status": db_status["status"], "latency_ms": db_status["latency_ms"]},
        "components": components,
        "delivery": {"run": latest_run.to_dict() if latest_run else None,
                     "deployment": latest_dep.to_dict() if latest_dep else None},
        "recent_activity": [a.to_dict() for a in
                            ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(8).all()],
        "demo_data_present": bool(Application.query.filter_by(is_demo=True).first()
                                  or Deployment.query.filter_by(is_demo=True).first()),
    }
