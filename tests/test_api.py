def test_overview_shape(admin_client):
    body = admin_client.get("/api/overview").get_json()
    assert body["status"] == "success"
    data = body["data"]
    for key in ("applications", "docker", "deployments", "pipelines", "system", "database", "components",
                "recent_activity", "delivery"):
        assert key in data
    assert data["applications"]["total"] == 1
    assert len(data["deployments"]["by_day"]) == 7


def test_applications_crud_and_validation(admin_client):
    bad = admin_client.post("/api/applications", json={"name": "x", "base_url": "ftp://nope"})
    assert bad.status_code == 422
    assert {"name", "base_url"} <= set(bad.get_json()["error"]["details"])

    ok = admin_client.post("/api/applications", json={"name": "Billing API", "base_url": "https://billing.test",
                                                       "health_path": "/api/health", "environment": "staging"})
    assert ok.status_code == 201
    new_id = ok.get_json()["data"]["id"]
    dup = admin_client.post("/api/applications", json={"name": "Billing API", "base_url": "https://billing.test"})
    assert dup.status_code == 409

    listing = admin_client.get("/api/applications").get_json()
    assert listing["meta"]["count"] == 2
    assert admin_client.delete(f"/api/applications/{new_id}").status_code == 200
    assert admin_client.delete(f"/api/applications/{new_id}").status_code == 404


def test_invalid_json_body(admin_client):
    resp = admin_client.post("/api/applications", data="not json", content_type="text/plain")
    assert resp.status_code == 400


def test_database_status_never_leaks_secrets(admin_client):
    resp = admin_client.get("/api/database/status")
    body = resp.get_json()
    assert body["data"]["status"] == "up"
    assert body["data"]["latency_ms"] is not None
    text = resp.get_data(as_text=True).lower()
    assert "password" not in text and "sqlite://" not in text


def test_activity_logs_record_login(admin_client):
    data = admin_client.get("/api/activity-logs?category=user").get_json()["data"]
    assert any("signed in" in e["message"] for e in data)


def test_monitoring_system_and_history(admin_client):
    data = admin_client.get("/api/monitoring/system").get_json()["data"]
    assert data["scope"] == "host"
    assert 0 <= data["cpu_percent"] <= 100
    assert data["memory"]["total"] > 0
    hist = admin_client.get("/api/monitoring/history?minutes=5").get_json()["data"]
    assert len(hist) >= 1


def test_settings_does_not_expose_token(app, admin_client):
    app.config["GITHUB_TOKEN"] = "ghp_supersecrettoken"
    app.config["GITHUB_REPOSITORIES"] = ["octo/repo"]
    resp = admin_client.get("/api/settings")
    assert "ghp_supersecrettoken" not in resp.get_data(as_text=True)
    assert resp.get_json()["data"]["github"]["token_configured"] is True


def test_dashboard_pages_render(admin_client):
    for path in ("/", "/applications", "/docker", "/pipelines", "/deployments", "/server", "/database",
                 "/activity", "/settings"):
        assert admin_client.get(path).status_code == 200, path
