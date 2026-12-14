from app.extensions import db
from app.models import Application, Deployment


def _payload(app_id, **over):
    base = {"application_id": app_id, "environment": "production", "version": "1.0.0",
            "commit_sha": "a1b2c3d4e5f6", "status": "success", "logs": "build ok"}
    base.update(over)
    return base


def _app_id(app):
    with app.app_context():
        return Application.query.first().id


def test_create_and_list_deployment(app, admin_client):
    resp = admin_client.post("/api/deployments", json=_payload(_app_id(app)))
    assert resp.status_code == 201
    dep = resp.get_json()["data"]
    assert dep["status"] == "success" and dep["rollback_status"] == "none"

    history = admin_client.get("/api/deployments/history").get_json()["data"]
    assert history["pagination"]["total"] == 1
    latest = admin_client.get("/api/deployments").get_json()["data"]
    assert latest["summary"]["success"] == 1 and len(latest["latest"]) == 1
    detail = admin_client.get(f"/api/deployments/{dep['id']}").get_json()["data"]
    assert detail["logs"] == "build ok"


def test_deployment_validation(app, admin_client):
    resp = admin_client.post("/api/deployments", json=_payload(999, commit_sha="zzz", status="exploded", version=""))
    assert resp.status_code == 422
    assert {"application_id", "commit_sha", "status", "version"} <= set(resp.get_json()["error"]["details"])


def test_history_filters(app, admin_client):
    aid = _app_id(app)
    admin_client.post("/api/deployments", json=_payload(aid, status="failed", version="1.0.1"))
    admin_client.post("/api/deployments", json=_payload(aid, status="success", version="1.0.2"))
    failed = admin_client.get("/api/deployments/history?status=failed").get_json()["data"]
    assert failed["pagination"]["total"] == 1 and failed["items"][0]["version"] == "1.0.1"


def test_rollback_records_history(app, admin_client):
    aid = _app_id(app)
    first = admin_client.post("/api/deployments", json=_payload(aid, version="1.0.0")).get_json()["data"]
    second = admin_client.post("/api/deployments", json=_payload(aid, version="1.1.0", commit_sha="bbbbbbb")).get_json()["data"]
    with app.app_context():  # make ordering unambiguous
        from datetime import timedelta
        d = db.session.get(Deployment, first["id"])
        d.deployed_at = d.deployed_at - timedelta(hours=1)
        db.session.commit()
    resp = admin_client.post(f"/api/deployments/{second['id']}/rollback")
    assert resp.status_code == 201
    record = resp.get_json()["data"]
    assert record["version"] == "1.0.0" and record["rollback_status"] == f"rollback_of_{second['id']}"
    assert admin_client.get(f"/api/deployments/{second['id']}").get_json()["data"]["status"] == "rolled_back"
    # cannot roll back twice
    assert admin_client.post(f"/api/deployments/{second['id']}/rollback").status_code == 409


def test_rollback_without_previous_version_conflicts(app, admin_client):
    only = admin_client.post("/api/deployments", json=_payload(_app_id(app))).get_json()["data"]
    assert admin_client.post(f"/api/deployments/{only['id']}/rollback").status_code == 409


def test_webhook_requires_valid_token(app, client):
    payload = {"application": "sample-api", "environment": "production", "version": "2.0.0",
               "commit_sha": "abcdef1", "status": "success"}
    assert client.post("/api/deployments/webhook", json=payload).status_code == 401
    assert client.post("/api/deployments/webhook", json=payload, headers={"X-Deploy-Token": "wrong"}).status_code == 401
    ok = client.post("/api/deployments/webhook", json=payload, headers={"X-Deploy-Token": "test-webhook-token"})
    assert ok.status_code == 201
    assert ok.get_json()["data"]["source"] == "github_actions"


def test_webhook_disabled_without_token(app, client):
    app.config["DEPLOY_WEBHOOK_TOKEN"] = ""
    assert client.post("/api/deployments/webhook", json={}).status_code == 404
