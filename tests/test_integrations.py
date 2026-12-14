from unittest.mock import MagicMock, patch

import requests

from app.integrations import github_actions
from app.models import Application
from app.services import docker_service, health_service


def _fake_run(**over):
    run = {"id": 111, "run_number": 7, "name": "CI/CD", "status": "completed", "conclusion": "success",
           "head_branch": "main", "head_sha": "a" * 40, "display_title": "Fix bug",
           "head_commit": {"message": "Fix bug\n\nlong body"}, "actor": {"login": "octocat"},
           "run_started_at": "2026-01-01T10:00:00Z", "updated_at": "2026-01-01T10:02:30Z",
           "html_url": "https://github.com/octo/repo/actions/runs/111"}
    run.update(over)
    return run


def test_normalize_run_computes_duration_and_commit_line():
    data = github_actions.normalize_run("octo/repo", _fake_run())
    assert data["duration_seconds"] == 150
    assert data["commit_message"] == "Fix bug"
    assert data["branch"] == "main" and data["actor"] == "octocat"


def test_fetch_runs_rejects_bad_repo_name():
    try:
        github_actions.fetch_runs("../etc/passwd", "t")
    except github_actions.GitHubError as exc:
        assert "Invalid repository" in str(exc)
    else:
        raise AssertionError("expected GitHubError")


def test_fetch_runs_maps_http_errors():
    resp = MagicMock(status_code=401, ok=False)
    with patch("app.integrations.github_actions.requests.get", return_value=resp):
        try:
            github_actions.fetch_runs("octo/repo", "bad")
        except github_actions.GitHubError as exc:
            assert "401" in str(exc)


def test_pipelines_endpoint_unconfigured(admin_client):
    body = admin_client.get("/api/pipelines").get_json()
    assert body["meta"]["configured"] is False and body["data"] == []
    assert admin_client.post("/api/pipelines/sync").status_code == 409


def test_pipeline_sync_stores_runs(app, admin_client):
    app.config["GITHUB_REPOSITORIES"] = ["octo/repo"]
    resp = MagicMock(status_code=200, ok=True)
    resp.json.return_value = {"workflow_runs": [_fake_run(), _fake_run(id=112, conclusion="failure")]}
    with patch("app.integrations.github_actions.requests.get", return_value=resp):
        out = admin_client.post("/api/pipelines/sync").get_json()["data"]
        assert out["created"] == 2
        again = admin_client.post("/api/pipelines/sync").get_json()["data"]
        assert again["created"] == 0 and again["updated"] == 2  # upsert, no duplicates
    runs = admin_client.get("/api/pipelines").get_json()["data"]
    assert {r["display_status"] for r in runs} == {"success", "failure"}


def test_health_probe_healthy_and_unhealthy():
    ok = MagicMock(status_code=200)
    with patch("app.services.health_service.requests.get", return_value=ok):
        assert health_service.probe("https://x.test/health", 1)["status"] == "healthy"
    bad = MagicMock(status_code=503)
    with patch("app.services.health_service.requests.get", return_value=bad):
        result = health_service.probe("https://x.test/health", 1)
        assert result["status"] == "unhealthy" and result["http_status"] == 503
    with patch("app.services.health_service.requests.get", side_effect=requests.ConnectTimeout("slow")):
        result = health_service.probe("https://x.test/health", 1)
        assert result["status"] == "unhealthy" and "ConnectTimeout" in result["error"]


def test_application_health_endpoint_records_checks_and_uptime(app, admin_client):
    with patch("app.services.health_service.requests.get", return_value=MagicMock(status_code=200)):
        data = admin_client.get("/api/applications/health").get_json()["data"]
    assert data[0]["status"] == "healthy" and data[0]["http_status"] == 200
    assert data[0]["uptime_24h"] == 100.0
    with patch("app.services.health_service.requests.get", side_effect=requests.ConnectionError("down")):
        data = admin_client.get("/api/applications/health").get_json()["data"]
    assert data[0]["status"] == "unhealthy" and data[0]["uptime_24h"] == 50.0
    logs = admin_client.get("/api/activity-logs?category=health").get_json()["data"]
    assert any("changed from healthy to unhealthy" in e["message"] for e in logs)


def test_docker_unavailable_is_handled_gracefully(admin_client):
    with patch("app.services.docker_service._client", side_effect=Exception("no socket")):
        body = admin_client.get("/api/docker/containers").get_json()["data"]
    assert body["available"] is False and body["containers"] == []


def test_docker_lists_containers_without_env_vars(app):
    container = MagicMock(status="running", short_id="abc123def456")
    container.name = "web"
    container.attrs = {"Config": {"Image": "nginx:1", "Env": ["SECRET=1"]}, "State": {"StartedAt": "2026-01-01T00:00:00.000000000Z"},
                       "NetworkSettings": {"Ports": {"80/tcp": [{"HostPort": "8080"}]}}, "Created": "x", "RestartCount": 0}
    client = MagicMock()
    client.containers.list.return_value = [container]
    with app.app_context(), patch("app.services.docker_service._client", return_value=client), \
            patch("app.services.docker_service._stats", return_value={"cpu_percent": 1.5, "memory_used": 10,
                                                                       "memory_limit": 100, "memory_percent": 10.0}):
        out = docker_service.list_containers()
    assert out["available"] and out["summary"] == {"running": 1, "total": 1}
    assert out["containers"][0]["ports"] == ["8080->80/tcp"]
    assert "SECRET" not in str(out)


def test_docker_control_is_disabled_by_default(admin_client):
    resp = admin_client.post("/api/docker/containers/abc123/restart")
    assert resp.status_code == 403
    assert admin_client.post("/api/docker/containers/abc123/delete").status_code == 400
    assert admin_client.post("/api/docker/containers/bad id!/restart").status_code in (400, 404)
