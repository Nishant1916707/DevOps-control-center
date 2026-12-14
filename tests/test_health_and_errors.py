from unittest.mock import patch


def test_health_endpoint_is_public_and_healthy(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "success"
    assert body["data"]["status"] == "healthy"
    assert body["data"]["database"] == "up"


def test_health_returns_503_when_database_down(client):
    with patch("app.routes.api.database_service.ping", return_value=False):
        resp = client.get("/api/health")
    assert resp.status_code == 503
    assert resp.get_json()["error"]["code"] == "database_unavailable"


def test_unknown_api_route_returns_json_404(client):
    resp = client.get("/api/does-not-exist")
    assert resp.status_code == 404
    assert resp.get_json()["status"] == "error"


def test_unhandled_exception_returns_generic_500(app, admin_client):
    app.config["PROPAGATE_EXCEPTIONS"] = False
    with patch("app.routes.api.overview_service.build_overview", side_effect=RuntimeError("secret detail")):
        resp = admin_client.get("/api/overview")
    assert resp.status_code == 500
    body = resp.get_json()
    assert body["error"]["code"] == "internal_error"
    assert "secret detail" not in resp.get_data(as_text=True)


def test_security_headers_present(client):
    resp = client.get("/api/health")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in resp.headers["Content-Security-Policy"]
