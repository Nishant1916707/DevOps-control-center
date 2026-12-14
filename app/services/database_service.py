"""Database health. Never returns credentials, host names or the connection string."""
import logging
import time

from sqlalchemy import text

from ..extensions import db
from ..models import (ActivityLog, Application, Deployment, MonitoringSnapshot, PipelineRun, User)

log = logging.getLogger(__name__)


def ping() -> bool:
    try:
        db.session.execute(text("SELECT 1"))
        return True
    except Exception:
        db.session.rollback()
        log.exception("Database ping failed")
        return False


def database_status() -> dict:
    started = time.perf_counter()
    try:
        db.session.execute(text("SELECT 1"))
        latency = round((time.perf_counter() - started) * 1000, 2)
    except Exception:
        db.session.rollback()
        log.exception("Database status check failed")
        return {"status": "down", "available": False, "latency_ms": None,
                "dialect": db.engine.dialect.name, "message": "Database is unreachable."}

    dialect = db.engine.dialect.name
    info = {"status": "up", "available": True, "latency_ms": latency, "dialect": dialect,
            "version": None, "active_connections": None, "size_bytes": None}
    try:
        if dialect == "postgresql":
            info["version"] = " ".join(db.session.execute(text("SHOW server_version")).scalar().split()[:1])
            info["active_connections"] = db.session.execute(
                text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")).scalar()
            info["size_bytes"] = db.session.execute(text("SELECT pg_database_size(current_database())")).scalar()
        elif dialect == "sqlite":
            info["version"] = db.session.execute(text("SELECT sqlite_version()")).scalar()
    except Exception:
        db.session.rollback()
        log.warning("Could not read extended database info", exc_info=True)

    pool = db.engine.pool
    info["pool"] = {"size": pool.size() if hasattr(pool, "size") else None,
                    "checked_out": pool.checkedout() if hasattr(pool, "checkedout") else None}
    info["records"] = {
        "users": User.query.count(), "applications": Application.query.count(),
        "deployments": Deployment.query.count(), "pipeline_runs": PipelineRun.query.count(),
        "activity_logs": ActivityLog.query.count(), "monitoring_snapshots": MonitoringSnapshot.query.count(),
    }
    info["message"] = "Database is healthy." if latency < 500 else "Database is slow to respond."
    return info
