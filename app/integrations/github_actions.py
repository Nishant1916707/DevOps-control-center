"""GitHub Actions REST API client. The token only ever comes from environment variables."""
import logging
import re
from datetime import datetime

import requests

log = logging.getLogger(__name__)
API = "https://api.github.com"
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class GitHubError(Exception):
    pass


def _parse(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None


def normalize_run(repo: str, run: dict) -> dict:
    started = _parse(run.get("run_started_at") or run.get("created_at"))
    updated = _parse(run.get("updated_at"))
    duration = None
    if run.get("status") == "completed" and started and updated:
        duration = max(int((updated - started).total_seconds()), 0)
    head = run.get("head_commit") or {}
    message = (head.get("message") or run.get("display_title") or "").splitlines()
    return {
        "repository": repo, "run_id": run["id"], "run_number": run.get("run_number"),
        "workflow_name": run.get("name") or "workflow", "status": run.get("status") or "unknown",
        "conclusion": run.get("conclusion"), "branch": run.get("head_branch"),
        "commit_sha": (run.get("head_sha") or "")[:40], "commit_message": (message[0] if message else "")[:255],
        "actor": (run.get("actor") or {}).get("login"), "duration_seconds": duration,
        "run_started_at": started, "html_url": run.get("html_url"),
    }


def fetch_runs(repo: str, token: str, per_page: int = 10) -> list[dict]:
    if not REPO_RE.match(repo):
        raise GitHubError(f"Invalid repository name '{repo}'. Use owner/repo.")
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "DevOpsControlCenter"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        resp = requests.get(f"{API}/repos/{repo}/actions/runs", params={"per_page": per_page},
                            headers=headers, timeout=10)
    except requests.RequestException as exc:
        raise GitHubError(f"Could not reach GitHub ({exc.__class__.__name__}).") from exc
    if resp.status_code == 401:
        raise GitHubError("GitHub rejected the token (401). Check GITHUB_TOKEN.")
    if resp.status_code == 403:
        raise GitHubError("GitHub denied access or rate limit reached (403).")
    if resp.status_code == 404:
        raise GitHubError(f"Repository '{repo}' not found, or the token cannot see it (404).")
    if not resp.ok:
        raise GitHubError(f"GitHub returned HTTP {resp.status_code}.")
    return [normalize_run(repo, r) for r in resp.json().get("workflow_runs", [])]
