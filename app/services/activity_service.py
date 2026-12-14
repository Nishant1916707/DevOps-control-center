import logging

from flask_login import current_user

from ..extensions import db
from ..models import ActivityLog

log = logging.getLogger(__name__)


def log_activity(category: str, severity: str, message: str, details=None, user=None, commit=True):
    """Write an event to the activity log (never raises into the caller)."""
    try:
        if user is None and current_user and current_user.is_authenticated:
            user = current_user
        entry = ActivityLog(
            category=category, severity=severity, message=message[:500], details=details,
            user_id=getattr(user, "id", None),
        )
        db.session.add(entry)
        if commit:
            db.session.commit()
        return entry
    except Exception:  # logging must never break a request
        db.session.rollback()
        log.exception("Could not write activity log")
        return None
