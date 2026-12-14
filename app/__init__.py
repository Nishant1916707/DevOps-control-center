"""Application factory."""
import logging
from pathlib import Path

from flask import Flask, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import get_config
from .extensions import csrf, db, limiter, login_manager, migrate
from .utils.logging import configure_logging
from .utils.responses import error_response

log = logging.getLogger(__name__)


def create_app(config_object=None):
    app = Flask(__name__)
    app.config.from_object(config_object or get_config())

    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY is not set. Add it to your environment / .env file.")

    configure_logging(app)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    if app.config["BEHIND_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    limiter.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"

    from . import models  # noqa: F401  (registers tables with SQLAlchemy)
    from .cli import register_cli
    from .routes import api_bp, auth_bp, pages_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(pages_bp)
    app.register_blueprint(api_bp)
    register_cli(app)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(models.User, int(user_id))

    @login_manager.unauthorized_handler
    def unauthorized():
        if request.path.startswith("/api/"):
            return error_response("unauthorized", "Authentication required.", 401)
        return redirect(url_for("auth.login", next=request.path))

    @app.context_processor
    def inject_globals():
        return {"app_name": app.config["APP_NAME"], "app_version": app.config["APP_VERSION"],
                "app_env": app.config["APP_ENV"]}

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    register_error_handlers(app)
    return app


def register_error_handlers(app):
    def respond(code, message, status):
        if request.path.startswith("/api/"):
            return error_response(code, message, status)
        return render_template("error.html", status=status, message=message), status

    @app.errorhandler(CSRFError)
    def csrf_error(exc):
        return respond("csrf_failed", "Security token missing or expired. Reload the page and try again.", 400)

    @app.errorhandler(HTTPException)
    def http_error(exc):
        code = (exc.name or "error").lower().replace(" ", "_")
        return respond(code, exc.description if exc.code < 500 else "Server error.", exc.code)

    @app.errorhandler(Exception)
    def unhandled(exc):
        db.session.rollback()
        log.exception("Unhandled error on %s %s", request.method, request.path)
        return respond("internal_error", "Something went wrong on the server.", 500)
