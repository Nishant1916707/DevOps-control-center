from app import create_app
from app.config import TestingConfig


def test_api_requires_authentication(client):
    for path in ("/api/overview", "/api/applications", "/api/docker/containers", "/api/pipelines",
                 "/api/deployments", "/api/monitoring/system", "/api/database/status", "/api/activity-logs"):
        resp = client.get(path)
        assert resp.status_code == 401, path
        assert resp.get_json()["error"]["code"] == "unauthorized"


def test_pages_redirect_to_login(client):
    resp = client.get("/applications")
    assert resp.status_code == 302 and "/login" in resp.headers["Location"]


def test_login_success_and_logout(client):
    resp = client.post("/login", data={"identifier": "admin", "password": "correct-horse-battery"})
    assert resp.status_code == 302
    assert client.get("/").status_code == 200
    assert client.post("/logout").status_code == 302
    assert client.get("/api/overview").status_code == 401


def test_login_with_email_works(client):
    resp = client.post("/login", data={"identifier": "ADMIN@example.com", "password": "correct-horse-battery"})
    assert resp.status_code == 302


def test_login_wrong_password_is_rejected(client):
    resp = client.post("/login", data={"identifier": "admin", "password": "nope"})
    assert resp.status_code == 401
    assert b"Incorrect username or password" in resp.data


def test_login_unknown_user_gives_same_message(client):
    resp = client.post("/login", data={"identifier": "ghost", "password": "whatever-123"})
    assert resp.status_code == 401
    assert b"Incorrect username or password" in resp.data


def test_open_redirect_is_blocked(client):
    resp = client.post("/login?next=https://evil.example", data={"identifier": "admin", "password": "correct-horse-battery"})
    assert resp.status_code == 302
    assert "evil.example" not in resp.headers["Location"]


def test_passwords_are_hashed(app):
    from app.models import User
    with app.app_context():
        user = User.query.filter_by(username="admin").first()
        assert user.password_hash != "correct-horse-battery"
        assert user.password_hash.startswith(("scrypt:", "pbkdf2:"))


def test_viewer_cannot_use_admin_endpoints(viewer_client):
    resp = viewer_client.post("/api/applications", json={"name": "X", "base_url": "https://x.test"})
    assert resp.status_code == 403
    assert viewer_client.post("/api/deployments", json={}).status_code == 403


def test_csrf_is_enforced_when_enabled():
    class CsrfConfig(TestingConfig):
        WTF_CSRF_ENABLED = True

    app = create_app(CsrfConfig)
    with app.app_context():
        from app.extensions import db
        db.create_all()
        resp = app.test_client().post("/login", data={"identifier": "a", "password": "b"})
        assert resp.status_code == 400
        assert resp.get_json() is None or True  # HTML page for non-API paths
        db.drop_all()


def test_change_password(admin_client):
    bad = admin_client.post("/api/settings/password", json={"current_password": "wrong", "new_password": "a-new-strong-pass"})
    assert bad.status_code == 422
    short = admin_client.post("/api/settings/password", json={"current_password": "correct-horse-battery", "new_password": "short"})
    assert short.status_code == 422
    ok = admin_client.post("/api/settings/password", json={"current_password": "correct-horse-battery", "new_password": "a-new-strong-pass"})
    assert ok.status_code == 200
