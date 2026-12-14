from ..extensions import db
from ..utils.timeutils import iso
from .base import TimestampMixin


class PipelineRun(TimestampMixin, db.Model):
    __tablename__ = "pipeline_runs"
    __table_args__ = (
        db.UniqueConstraint("repository", "run_id", name="repo_run"),
        db.Index("ix_pipeline_runs_started", "run_started_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    repository = db.Column(db.String(140), nullable=False)
    run_id = db.Column(db.BigInteger, nullable=False)
    run_number = db.Column(db.Integer)
    workflow_name = db.Column(db.String(140), nullable=False)
    status = db.Column(db.String(30), nullable=False)  # queued | in_progress | completed
    conclusion = db.Column(db.String(30))  # success | failure | cancelled | ...
    branch = db.Column(db.String(140))
    commit_sha = db.Column(db.String(40))
    commit_message = db.Column(db.String(255))
    actor = db.Column(db.String(80))
    duration_seconds = db.Column(db.Integer)
    run_started_at = db.Column(db.DateTime(timezone=True))
    html_url = db.Column(db.String(300))
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id", ondelete="SET NULL"))
    is_demo = db.Column(db.Boolean, nullable=False, default=False)

    application = db.relationship("Application", back_populates="pipeline_runs")

    @property
    def display_status(self) -> str:
        return self.conclusion if self.status == "completed" and self.conclusion else self.status

    def to_dict(self):
        return {
            "id": self.id,
            "repository": self.repository,
            "run_id": self.run_id,
            "run_number": self.run_number,
            "workflow": self.workflow_name,
            "status": self.status,
            "conclusion": self.conclusion,
            "display_status": self.display_status,
            "branch": self.branch,
            "commit_sha": self.commit_sha,
            "commit_message": self.commit_message,
            "actor": self.actor,
            "duration_seconds": self.duration_seconds,
            "started_at": iso(self.run_started_at),
            "url": self.html_url,
            "is_demo": self.is_demo,
        }
