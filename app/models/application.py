from ..extensions import db
from ..utils.timeutils import iso, utcnow
from .base import TimestampMixin

ENVIRONMENTS = ("development", "staging", "production")
HEALTH_STATES = ("healthy", "unhealthy", "unknown")


class Application(TimestampMixin, db.Model):
    __tablename__ = "applications"
    __table_args__ = (
        db.CheckConstraint("environment IN ('development','staging','production')", name="environment_valid"),
        db.CheckConstraint("last_status IN ('healthy','unhealthy','unknown')", name="status_valid"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    slug = db.Column(db.String(80), unique=True, nullable=False, index=True)
    description = db.Column(db.String(255))
    base_url = db.Column(db.String(255), nullable=False)
    health_path = db.Column(db.String(200), nullable=False, default="/api/health")
    environment = db.Column(db.String(20), nullable=False, default="production")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    is_self = db.Column(db.Boolean, nullable=False, default=False)  # this dashboard itself
    is_demo = db.Column(db.Boolean, nullable=False, default=False)  # simulated sample data

    last_status = db.Column(db.String(20), nullable=False, default="unknown")
    last_http_status = db.Column(db.Integer)
    last_response_ms = db.Column(db.Float)
    last_checked_at = db.Column(db.DateTime(timezone=True))
    last_error = db.Column(db.String(255))

    deployments = db.relationship("Deployment", back_populates="application", cascade="all, delete-orphan")
    health_checks = db.relationship("ApplicationHealthCheck", back_populates="application", cascade="all, delete-orphan")
    pipeline_runs = db.relationship("PipelineRun", back_populates="application", passive_deletes=True)

    def to_dict(self, uptime_24h=None):
        return {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "description": self.description,
            "base_url": self.base_url,
            "health_path": self.health_path,
            "environment": self.environment,
            "is_active": self.is_active,
            "is_self": self.is_self,
            "is_demo": self.is_demo,
            "status": self.last_status,
            "http_status": self.last_http_status,
            "response_ms": self.last_response_ms,
            "last_checked_at": iso(self.last_checked_at),
            "error": self.last_error,
            "uptime_24h": uptime_24h,
            "created_at": iso(self.created_at),
        }


class ApplicationHealthCheck(db.Model):
    """One row per health probe. Used to calculate uptime percentages."""

    __tablename__ = "application_health_checks"
    __table_args__ = (db.Index("ix_health_checks_app_time", "application_id", "checked_at"),)

    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    status = db.Column(db.String(20), nullable=False)
    http_status = db.Column(db.Integer)
    response_ms = db.Column(db.Float)
    error = db.Column(db.String(255))
    checked_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    application = db.relationship("Application", back_populates="health_checks")
