"""REST API. Every endpoint requires login except /api/health and the token-protected webhook."""
import hmac
import logging
import re
import sys
import platform

from flask import Blueprint, current_app, request
from flask_login import current_user

from ..extensions import csrf, db, limiter
from ..models import ActivityLog, Application, Deployment
from ..models.application import ENVIRONMENTS
from ..models.deployment import DEPLOY_STATUSES
from ..services import (database_service, docker_service, health_service, overview_service,
                        pipeline_service, system_service)
from ..services.activity_service import log_activity
from ..utils.responses import error_response, success
from ..utils.security import admin_required
from ..utils.timeutils import iso, utcnow
from ..utils.validation import SHA_RE, clean_str, slugify, valid_http_url, valid_path

log = logging.getLogger(__name__)
bp = Blueprint("api", __name__, url_prefix="/api")
PUBLIC_ENDPOINTS = {"api.health", "api.deploy_webhook"}


@bp.before_request
def require_authentication():
    """Secure by default: everything is private unless listed in PUBLIC_ENDPOINTS."""
    if request.endpoint in PUBLIC_ENDPOINTS or request.method == "OPTIONS":
        return None
    if not current_user.is_authenticated:
        return error_response("unauthorized", "Authentication required.", 401)
    return None


def _json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def _validation_error(errors):
    return error_response("validation_error", "Some fields are invalid.", 422, details=errors)


# ------------------------------------------------------------------ health
@bp.get("/health")
@limiter.exempt
def health():
    """Public liveness/readiness probe used by Docker, Render and CI."""
    if database_service.ping():
        return success({"status": "healthy", "service": current_app.config["APP_NAME"],
                        "version": current_app.config["APP_VERSION"], "database": "up"})
    return error_response("database_unavailable", "Database connection failed.", 503)


# ---------------------------------------------------------------- overview
@bp.get("/overview")
def overview():
    return success(overview_service.build_overview())


# ------------------------------------------------------------ applications
def _parse_application(payload):
    errors = {}
    name = clean_str(payload.get("name"), 80)
    base_url = clean_str(payload.get("base_url"), 255)
    health_path = clean_str(payload.get("health_path") or "/api/health", 200)
    environment = clean_str(payload.get("environment") or "production", 20)
    if len(name) < 2:
        errors["name"] = "Name must be 2-80 characters."
    if not valid_http_url(base_url):
        errors["base_url"] = "Must be a valid http(s) URL, e.g. https://my-app.onrender.com"
    if not valid_path(health_path):
        errors["health_path"] = "Must start with / and contain no spaces."
    if environment not in ENVIRONMENTS:
        errors["environment"] = f"Must be one of: {', '.join(ENVIRONMENTS)}."
    return errors, {"name": name, "base_url": base_url, "health_path": health_path, "environment": environment,
                    "description": clean_str(payload.get("description"), 255) or None}


@bp.get("/applications")
def applications():
    apps = Application.query.order_by(Application.name).all()
    return success(health_service.serialize(apps), meta={"count": len(apps)})


@bp.post("/applications")
@admin_required
@limiter.limit("30 per hour")
def create_application():
    payload = _json_body()
    if payload is None:
        return error_response("invalid_json", "Request body must be a JSON object.", 400)
    errors, fields = _parse_application(payload)
    if errors:
        return _validation_error(errors)
    slug = slugify(fields["name"])
    if Application.query.filter((Application.name == fields["name"]) | (Application.slug == slug)).first():
        return error_response("conflict", "An application with this name already exists.", 409)
    app_obj = Application(slug=slug, **fields)
    db.session.add(app_obj)
    db.session.commit()
    log_activity("health", "info", f"Application '{app_obj.name}' registered.")
    return success(app_obj.to_dict(), 201)


@bp.delete("/applications/<int:app_id>")
@admin_required
def delete_application(app_id):
    app_obj = db.session.get(Application, app_id)
    if not app_obj:
        return error_response("not_found", "Application not found.", 404)
    if app_obj.is_self:
        return error_response("forbidden", "The dashboard cannot remove itself.", 403)
    name = app_obj.name
    db.session.delete(app_obj)
    db.session.commit()
    log_activity("health", "warning", f"Application '{name}' removed.")
    return success({"deleted": app_id})


@bp.get("/applications/health")
@limiter.limit("30 per minute")
def applications_health():
    """Runs a live HTTP probe against every active application."""
    apps = Application.query.filter_by(is_active=True).order_by(Application.name).all()
    health_service.check_applications(apps, current_app.config["HEALTH_CHECK_TIMEOUT"])
    return success(health_service.serialize(apps), meta={"count": len(apps)})


@bp.post("/applications/<int:app_id>/check")
@limiter.limit("30 per minute")
def check_application(app_id):
    app_obj = db.session.get(Application, app_id)
    if not app_obj:
        return error_response("not_found", "Application not found.", 404)
    health_service.check_applications([app_obj], current_app.config["HEALTH_CHECK_TIMEOUT"])
    return success(health_service.serialize([app_obj])[0])


# ------------------------------------------------------------------ docker
@bp.get("/docker/containers")
@limiter.limit("20 per minute")
def docker_containers():
    return success(docker_service.list_containers(include_stats=True))


@bp.post("/docker/containers/<container_id>/<action>")
@admin_required
@limiter.limit("10 per minute")
def docker_action(container_id, action):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", container_id):
        return error_response("invalid_id", "Invalid container identifier.", 400)
    try:
        result = docker_service.control_container(container_id, action)
    except ValueError as exc:
        return error_response("invalid_action", str(exc), 400)
    except PermissionError as exc:
        return error_response("forbidden", str(exc), 403)
    except Exception as exc:
        log.warning("Docker action failed: %s", exc)
        return error_response("docker_error", "Docker could not complete that action.", 502)
    log_activity("system", "warning", f"Container {result['name']} {action} requested.")
    return success(result)


# --------------------------------------------------------------- pipelines
@bp.get("/pipelines")
def pipelines():
    pipeline_service.maybe_sync()
    return success(pipeline_service.list_runs(), meta={
        "configured": pipeline_service.is_configured(),
        "repositories": current_app.config["GITHUB_REPOSITORIES"],
        "sync_errors": pipeline_service.last_errors(),
        "token_configured": bool(current_app.config["GITHUB_TOKEN"]),
    })


@bp.post("/pipelines/sync")
@admin_required
@limiter.limit("6 per minute")
def pipelines_sync():
    if not pipeline_service.is_configured():
        return error_response("not_configured", "Set GITHUB_REPOSITORIES (and GITHUB_TOKEN) first.", 409)
    return success(pipeline_service.sync())


# ------------------------------------------------------------- deployments
def _parse_deployment(payload):
    errors = {}
    app_id = payload.get("application_id")
    environment = clean_str(payload.get("environment") or "production", 20)
    version = clean_str(payload.get("version"), 64)
    sha = clean_str(payload.get("commit_sha"), 40)
    status = clean_str(payload.get("status") or "success", 20)
    logs = payload.get("logs")
    if not isinstance(app_id, int) or not db.session.get(Application, app_id):
        errors["application_id"] = "Select an existing application."
    if environment not in ENVIRONMENTS:
        errors["environment"] = f"Must be one of: {', '.join(ENVIRONMENTS)}."
    if not version:
        errors["version"] = "Version is required (max 64 characters)."
    if not SHA_RE.match(sha):
        errors["commit_sha"] = "Must be a 7-40 character hexadecimal commit id."
    if status not in DEPLOY_STATUSES:
        errors["status"] = f"Must be one of: {', '.join(DEPLOY_STATUSES)}."
    if logs is not None and (not isinstance(logs, str) or len(logs) > 20000):
        errors["logs"] = "Logs must be text up to 20,000 characters."
    return errors, {"application_id": app_id, "environment": environment, "version": version,
                    "commit_sha": sha.lower(), "status": status, "logs": logs}


@bp.get("/deployments")
def deployments():
    """Latest deployment of every application plus overall counters."""
    latest = []
    for app_obj in Application.query.order_by(Application.name).all():
        dep = (Deployment.query.filter_by(application_id=app_obj.id)
               .order_by(Deployment.deployed_at.desc()).first())
        if dep:
            latest.append(dep.to_dict())
    summary = {s: Deployment.query.filter_by(status=s).count() for s in DEPLOY_STATUSES}
    return success({"summary": summary, "latest": latest})


@bp.get("/deployments/history")
def deployments_history():
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(max(request.args.get("per_page", 20, type=int), 1), 100)
    query = Deployment.query
    for field in ("environment", "status"):
        value = request.args.get(field)
        if value:
            query = query.filter(getattr(Deployment, field) == value)
    app_id = request.args.get("application_id", type=int)
    if app_id:
        query = query.filter(Deployment.application_id == app_id)
    pager = query.order_by(Deployment.deployed_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    return success({"items": [d.to_dict() for d in pager.items],
                    "pagination": {"page": page, "per_page": per_page, "total": pager.total, "pages": pager.pages}})


@bp.get("/deployments/<int:dep_id>")
def deployment_detail(dep_id):
    dep = db.session.get(Deployment, dep_id)
    if not dep:
        return error_response("not_found", "Deployment not found.", 404)
    return success(dep.to_dict(include_logs=True))


@bp.post("/deployments")
@admin_required
@limiter.limit("60 per hour")
def create_deployment():
    payload = _json_body()
    if payload is None:
        return error_response("invalid_json", "Request body must be a JSON object.", 400)
    errors, fields = _parse_deployment(payload)
    if errors:
        return _validation_error(errors)
    dep = Deployment(**fields, source="manual", triggered_by_id=current_user.id)
    db.session.add(dep)
    db.session.commit()
    log_activity("deployment", "success" if dep.status == "success" else "info",
                 f"Deployment {dep.version} of {dep.application.name} to {dep.environment}: {dep.status}.")
    return success(dep.to_dict(), 201)


@bp.post("/deployments/<int:dep_id>/rollback")
@admin_required
@limiter.limit("20 per hour")
def rollback_deployment(dep_id):
    """Records a rollback in the history. It does NOT change anything on your servers."""
    dep = db.session.get(Deployment, dep_id)
    if not dep:
        return error_response("not_found", "Deployment not found.", 404)
    if dep.status != "success":
        return error_response("conflict", "Only successful deployments can be rolled back.", 409)
    target = (Deployment.query.filter(
        Deployment.application_id == dep.application_id, Deployment.environment == dep.environment,
        Deployment.status == "success", Deployment.deployed_at < dep.deployed_at, Deployment.id != dep.id)
        .order_by(Deployment.deployed_at.desc()).first())
    if not target:
        return error_response("conflict", "There is no earlier successful deployment to roll back to.", 409)
    dep.status = "rolled_back"
    record = Deployment(application_id=dep.application_id, environment=dep.environment, version=target.version,
                        commit_sha=target.commit_sha, status="success", source="rollback",
                        rollback_of_id=dep.id, triggered_by_id=current_user.id,
                        logs=f"Rollback recorded from {dep.version} to {target.version} by {current_user.username}.")
    db.session.add(record)
    db.session.commit()
    log_activity("deployment", "warning",
                 f"{dep.application.name} rolled back from {dep.version} to {target.version} ({dep.environment}).")
    return success(record.to_dict(), 201)


@bp.post("/deployments/webhook")
@csrf.exempt
@limiter.limit("30 per minute")
def deploy_webhook():
    """Lets GitHub Actions record a deployment. Authenticated with a shared token header."""
    expected = current_app.config["DEPLOY_WEBHOOK_TOKEN"]
    if not expected:
        return error_response("not_found", "Webhook is not enabled.", 404)
    supplied = request.headers.get("X-Deploy-Token", "")
    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        log_activity("system", "warning", "Deployment webhook called with an invalid token.")
        return error_response("unauthorized", "Invalid deploy token.", 401)
    payload = _json_body()
    if payload is None:
        return error_response("invalid_json", "Request body must be a JSON object.", 400)
    app_obj = Application.query.filter_by(slug=clean_str(payload.get("application"), 80)).first()
    payload = {**payload, "application_id": app_obj.id if app_obj else None}
    errors, fields = _parse_deployment(payload)
    if errors:
        return _validation_error(errors)
    dep = Deployment(**fields, source="github_actions")
    db.session.add(dep)
    db.session.commit()
    log_activity("deployment", "success" if dep.status == "success" else "error",
                 f"CI recorded deployment {dep.version} of {app_obj.name}: {dep.status}.", user=None)
    return success(dep.to_dict(), 201)


# -------------------------------------------------------------- monitoring
@bp.get("/monitoring/system")
@limiter.limit("60 per minute")
def monitoring_system():
    metrics = system_service.host_metrics()
    system_service.record_snapshot(metrics)
    return success(metrics)


@bp.get("/monitoring/history")
def monitoring_history():
    minutes = min(max(request.args.get("minutes", 60, type=int), 1), 1440)
    return success(system_service.history(minutes))


@bp.get("/database/status")
@limiter.limit("30 per minute")
def database_status():
    return success(database_service.database_status())


# ----------------------------------------------------------- activity logs
@bp.get("/activity-logs")
def activity_logs():
    query = ActivityLog.query
    for field in ("severity", "category"):
        value = request.args.get(field)
        if value:
            query = query.filter(getattr(ActivityLog, field) == value)
    limit = min(max(request.args.get("limit", 50, type=int), 1), 200)
    rows = query.order_by(ActivityLog.created_at.desc()).limit(limit).all()
    return success([r.to_dict() for r in rows], meta={"count": len(rows)})


# ---------------------------------------------------------------- settings
@bp.get("/settings")
def settings():
    cfg = current_app.config
    docker = docker_service.list_containers(include_stats=False)
    return success({
        "application": {"name": cfg["APP_NAME"], "version": cfg["APP_VERSION"], "environment": cfg["APP_ENV"]},
        "github": {"configured": pipeline_service.is_configured(), "repositories": cfg["GITHUB_REPOSITORIES"],
                   "token_configured": bool(cfg["GITHUB_TOKEN"])},
        "database": {"dialect": db.engine.dialect.name, "available": database_service.ping()},
        "environment": {"python": sys.version.split()[0], "platform": platform.platform(),
                        "in_container": system_service.running_in_container(),
                        "docker_available": docker["available"],
                        "docker_control_enabled": cfg["DOCKER_CONTROL_ENABLED"],
                        "deploy_webhook_enabled": bool(cfg["DEPLOY_WEBHOOK_TOKEN"])},
        "user": current_user.to_dict(),
    })


@bp.post("/settings/password")
@limiter.limit("5 per minute")
def change_password():
    payload = _json_body() or {}
    current, new = payload.get("current_password", ""), payload.get("new_password", "")
    if not isinstance(current, str) or not isinstance(new, str):
        return error_response("invalid_json", "Passwords must be strings.", 400)
    if not current_user.check_password(current):
        return _validation_error({"current_password": "Current password is incorrect."})
    if len(new) < 10 or len(new) > 128:
        return _validation_error({"new_password": "Use 10-128 characters."})
    current_user.set_password(new)
    db.session.commit()
    log_activity("user", "info", f"{current_user.username} changed their password.")
    return success({"changed_at": iso(utcnow())})
