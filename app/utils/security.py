"""Authorization helpers."""
from functools import wraps
from urllib.parse import urlparse

from flask_login import current_user

from .responses import error_response


def admin_required(view):
    """Allow only authenticated users with role 'admin' (least privilege)."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return error_response("unauthorized", "Authentication required.", 401)
        if current_user.role != "admin":
            return error_response("forbidden", "Administrator role required.", 403)
        return view(*args, **kwargs)

    return wrapper


def is_safe_redirect(target: str | None) -> bool:
    """Prevent open-redirect attacks on the login `next` parameter."""
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.netloc and not parsed.scheme and target.startswith("/") and not target.startswith("//")
