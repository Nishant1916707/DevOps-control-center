"""Environment-based configuration. Every secret comes from environment variables."""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.pool import StaticPool

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        # Local fallback so the app boots without Docker. Production uses PostgreSQL.
        return f"sqlite:///{BASE_DIR / 'instance' / 'dev.db'}"
    # Render / Heroku style URLs -> SQLAlchemy + psycopg2 driver
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return url


class BaseConfig:
    APP_ENV = "base"
    APP_NAME = "DevOps Control Center"
    APP_VERSION = os.getenv("APP_VERSION", "1.0.0")

    SECRET_KEY = os.getenv("SECRET_KEY")
    DEBUG = False
    TESTING = False

    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 300}

    # Sessions / cookies
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8  # 8 hours
    WTF_CSRF_TIME_LIMIT = None  # token valid for the whole session

    # Rate limiting (memory storage is per-process; use Redis when you scale out)
    RATELIMIT_ENABLED = True
    RATELIMIT_DEFAULT = "300 per minute"
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    # Monitoring
    HEALTH_CHECK_TIMEOUT = float(os.getenv("HEALTH_CHECK_TIMEOUT", "3"))
    SELF_BASE_URL = os.getenv("SELF_BASE_URL", "")
    DOCKER_CONTROL_ENABLED = _bool("DOCKER_CONTROL_ENABLED", False)

    # Integrations (secrets stay in the environment, never in the database)
    GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
    GITHUB_REPOSITORIES = [
        r.strip() for r in os.getenv("GITHUB_REPOSITORIES", "").split(",") if r.strip()
    ]
    GITHUB_SYNC_INTERVAL = int(os.getenv("GITHUB_SYNC_INTERVAL", "60"))
    DEPLOY_WEBHOOK_TOKEN = os.getenv("DEPLOY_WEBHOOK_TOKEN", "").strip()

    # Logging
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    LOG_JSON = False
    BEHIND_PROXY = False


class DevelopmentConfig(BaseConfig):
    APP_ENV = "development"
    DEBUG = True
    SECRET_KEY = os.getenv("SECRET_KEY") or "dev-only-insecure-key"
    LOG_LEVEL = os.getenv("LOG_LEVEL", "DEBUG")


class ProductionConfig(BaseConfig):
    APP_ENV = "production"
    # Secure cookies need HTTPS. Local docker compose runs plain http, so it sets the override to "false".
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE_OVERRIDE", "").strip().lower() != "false"
    LOG_JSON = True
    BEHIND_PROXY = True  # Render terminates TLS in front of the container


class TestingConfig(BaseConfig):
    APP_ENV = "testing"
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {
        "poolclass": StaticPool,
        "connect_args": {"check_same_thread": False},
    }
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    GITHUB_TOKEN = ""
    GITHUB_REPOSITORIES = []
    DEPLOY_WEBHOOK_TOKEN = "test-webhook-token"
    DOCKER_CONTROL_ENABLED = False
    LOG_LEVEL = "WARNING"


CONFIGS = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}


def get_config():
    return CONFIGS.get(os.getenv("APP_ENV", "development").lower(), DevelopmentConfig)
