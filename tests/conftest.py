import pytest

from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.models import Application, User


@pytest.fixture()
def app():
    application = create_app(TestingConfig)
    with application.app_context():
        db.create_all()
        admin = User(username="admin", email="admin@example.com", role="admin")
        admin.set_password("correct-horse-battery")
        viewer = User(username="viewer", email="viewer@example.com", role="viewer")
        viewer.set_password("viewer-password-123")
        sample = Application(name="Sample API", slug="sample-api", base_url="https://example.test",
                             health_path="/health", environment="production")
        db.session.add_all([admin, viewer, sample])
        db.session.commit()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def _login(client, identifier, password):
    return client.post("/login", data={"identifier": identifier, "password": password})


@pytest.fixture()
def admin_client(client):
    assert _login(client, "admin", "correct-horse-battery").status_code == 302
    return client


@pytest.fixture()
def viewer_client(app):
    c = app.test_client()
    assert _login(c, "viewer", "viewer-password-123").status_code == 302
    return c
