from flask import Blueprint, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db, limiter
from ..models import User
from ..services.activity_service import log_activity
from ..utils.security import is_safe_redirect
from ..utils.timeutils import utcnow

bp = Blueprint("auth", __name__)

# Used to burn the same CPU time when the user does not exist (prevents user enumeration by timing).
_DUMMY_HASH = generate_password_hash("not-a-real-password")


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("pages.overview"))
    error = None
    if request.method == "POST":
        identifier = (request.form.get("identifier") or "").strip().lower()
        password = request.form.get("password") or ""
        user = User.query.filter(
            (db.func.lower(User.username) == identifier) | (db.func.lower(User.email) == identifier)
        ).first()
        valid = user.check_password(password) if user else (check_password_hash(_DUMMY_HASH, password) and False)
        if user and valid and user.active:
            session.clear()
            login_user(user)
            session.permanent = True
            user.last_login_at = utcnow()
            db.session.commit()
            log_activity("user", "info", f"{user.username} signed in.", user=user)
            nxt = request.args.get("next")
            return redirect(nxt if is_safe_redirect(nxt) else url_for("pages.overview"))
        log_activity("user", "warning", "Failed sign-in attempt.", details={"identifier_length": len(identifier)})
        error = "Incorrect username or password."
    return render_template("login.html", error=error), (401 if error else 200)


@bp.post("/logout")
@login_required
def logout():
    log_activity("user", "info", f"{current_user.username} signed out.")
    logout_user()
    session.clear()
    return redirect(url_for("auth.login"))
