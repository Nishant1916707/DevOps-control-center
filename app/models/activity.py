from ..extensions import db
from ..utils.timeutils import iso, utcnow

SEVERITIES = ("info", "success", "warning", "error")
CATEGORIES = ("user", "deployment", "pipeline", "health", "system")


class ActivityLog(db.Model):
    __tablename__ = "activity_logs"
    __table_args__ = (
        db.CheckConstraint("severity IN ('info','success','warning','error')", name="severity_valid"),
        db.Index("ix_activity_logs_created", "created_at"),
        db.Index("ix_activity_logs_severity", "severity"),
    )

    id = db.Column(db.Integer, primary_key=True)
    severity = db.Column(db.String(10), nullable=False, default="info")
    category = db.Column(db.String(20), nullable=False, default="system")
    message = db.Column(db.String(500), nullable=False)
    details = db.Column(db.JSON)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="activity_logs")

    def to_dict(self):
        return {
            "id": self.id,
            "severity": self.severity,
            "category": self.category,
            "message": self.message,
            "user": self.user.username if self.user else None,
            "created_at": iso(self.created_at),
        }
