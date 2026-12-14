from ..extensions import db
from ..utils.timeutils import iso, utcnow


class MonitoringSnapshot(db.Model):
    """Host metrics sampled over time (powers the CPU / memory history chart)."""

    __tablename__ = "monitoring_snapshots"
    __table_args__ = (db.Index("ix_monitoring_snapshots_created", "created_at"),)

    id = db.Column(db.Integer, primary_key=True)
    cpu_percent = db.Column(db.Float, nullable=False)
    memory_percent = db.Column(db.Float, nullable=False)
    disk_percent = db.Column(db.Float, nullable=False)
    net_bytes_sent = db.Column(db.BigInteger)
    net_bytes_recv = db.Column(db.BigInteger)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    def to_dict(self):
        return {
            "t": iso(self.created_at),
            "cpu": self.cpu_percent,
            "memory": self.memory_percent,
            "disk": self.disk_percent,
        }
