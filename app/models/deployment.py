from ..extensions import db
from ..utils.timeutils import iso, utcnow
from .base import TimestampMixin

DEPLOY_STATUSES = ("pending", "in_progress", "success", "failed", "rolled_back")
SOURCES = ("manual", "github_actions", "rollback", "demo")


class Deployment(TimestampMixin, db.Model):
    __tablename__ = "deployments"
    __table_args__ = (
        db.CheckConstraint("status IN ('pending','in_progress','success','failed','rolled_back')", name="status_valid"),
        db.CheckConstraint("environment IN ('development','staging','production')", name="environment_valid"),
        db.Index("ix_deployments_app_created", "application_id", "created_at"),
        db.Index("ix_deployments_status", "status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    environment = db.Column(db.String(20), nullable=False, default="production")
    version = db.Column(db.String(64), nullable=False)
    commit_sha = db.Column(db.String(40), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending")
    logs = db.Column(db.Text)
    source = db.Column(db.String(20), nullable=False, default="manual")
    rollback_of_id = db.Column(db.Integer, db.ForeignKey("deployments.id", ondelete="SET NULL"))
    triggered_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    deployed_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    is_demo = db.Column(db.Boolean, nullable=False, default=False)

    application = db.relationship("Application", back_populates="deployments")
    triggered_by = db.relationship("User", back_populates="deployments")

    @property
    def rollback_status(self) -> str:
        if self.status == "rolled_back":
            return "rolled_back"
        if self.rollback_of_id:
            return f"rollback_of_{self.rollback_of_id}"
        return "none"

    def to_dict(self, include_logs=False):
        data = {
            "id": self.id,
            "application_id": self.application_id,
            "application": self.application.name if self.application else None,
            "environment": self.environment,
            "version": self.version,
            "commit_sha": self.commit_sha,
            "status": self.status,
            "source": self.source,
            "rollback_status": self.rollback_status,
            "triggered_by": self.triggered_by.username if self.triggered_by else None,
            "deployed_at": iso(self.deployed_at),
            "is_demo": self.is_demo,
            "has_logs": bool(self.logs),
        }
        if include_logs:
            data["logs"] = self.logs
        return data
