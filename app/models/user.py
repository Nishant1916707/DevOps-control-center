from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..utils.timeutils import iso
from .base import TimestampMixin

ROLES = ("admin", "viewer")


class User(UserMixin, TimestampMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = (db.CheckConstraint("role IN ('admin','viewer')", name="role_valid"),)

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), unique=True, nullable=False, index=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="viewer")
    active = db.Column(db.Boolean, nullable=False, default=True)
    last_login_at = db.Column(db.DateTime(timezone=True))

    deployments = db.relationship("Deployment", back_populates="triggered_by")
    activity_logs = db.relationship("ActivityLog", back_populates="user")

    @property
    def is_active(self):  # Flask-Login hook
        return self.active

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)  # salted scrypt hash

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "role": self.role,
            "last_login_at": iso(self.last_login_at),
            "created_at": iso(self.created_at),
        }
