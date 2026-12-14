import logging
import time

from flask import current_app

from ..extensions import db
from ..integrations.github_actions import GitHubError, fetch_runs
from ..models import PipelineRun
from .activity_service import log_activity

log = logging.getLogger(__name__)
_last_sync = {"at": 0.0, "errors": {}}


def is_configured() -> bool:
    return bool(current_app.config["GITHUB_REPOSITORIES"])


def sync() -> dict:
    """Pull the latest runs from GitHub and upsert them into PostgreSQL."""
    token = current_app.config["GITHUB_TOKEN"]
    created = updated = 0
    errors = {}
    for repo in current_app.config["GITHUB_REPOSITORIES"]:
        try:
            runs = fetch_runs(repo, token)
        except GitHubError as exc:
            errors[repo] = str(exc)
            log_activity("pipeline", "error", f"GitHub sync failed for {repo}: {exc}")
            continue
        for data in runs:
            row = PipelineRun.query.filter_by(repository=repo, run_id=data["run_id"]).first()
            if row is None:
                row = PipelineRun(**data)
                db.session.add(row)
                created += 1
                if data["conclusion"] == "failure":
                    log_activity("pipeline", "error", f"{repo}: workflow '{data['workflow_name']}' failed on {data['branch']}.", commit=False)
            else:
                for key, value in data.items():
                    setattr(row, key, value)
                updated += 1
        db.session.commit()
    _last_sync.update(at=time.time(), errors=errors)
    return {"created": created, "updated": updated, "errors": errors}


def maybe_sync() -> None:
    if is_configured() and time.time() - _last_sync["at"] >= current_app.config["GITHUB_SYNC_INTERVAL"]:
        try:
            sync()
        except Exception:
            db.session.rollback()
            log.exception("Pipeline sync crashed")


def last_errors() -> dict:
    return _last_sync["errors"]


def list_runs(limit: int = 50) -> list[dict]:
    rows = PipelineRun.query.order_by(PipelineRun.run_started_at.desc().nullslast()).limit(limit).all()
    return [r.to_dict() for r in rows]
