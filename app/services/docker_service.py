"""Docker SDK integration.

SECURITY NOTES
- Reading container info needs access to the Docker socket. Anyone who can talk to the socket
  can control the whole host, so this app only ever calls a short allow-list of methods.
- Environment variables of containers are NEVER returned (they often contain secrets).
- Start/stop/restart are disabled unless DOCKER_CONTROL_ENABLED=true, and admin-only.
"""
import logging
import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from flask import current_app

log = logging.getLogger(__name__)
ALLOWED_ACTIONS = {"start", "stop", "restart"}
MAX_STATS = 20


def _client():
    import docker  # imported lazily so the app still boots when Docker is absent

    client = docker.from_env(timeout=5)
    client.ping()
    return client


def _parse_time(value):
    if not value or value.startswith("0001"):
        return None
    try:
        return datetime.fromisoformat(value[:26].rstrip("Z") + "+00:00")
    except ValueError:
        return None


def _stats(container) -> dict:
    try:
        s = container.stats(stream=False)
        cpu_d = s["cpu_stats"]["cpu_usage"]["total_usage"] - s["precpu_stats"]["cpu_usage"]["total_usage"]
        sys_d = s["cpu_stats"].get("system_cpu_usage", 0) - s["precpu_stats"].get("system_cpu_usage", 0)
        cpus = s["cpu_stats"].get("online_cpus") or len(s["cpu_stats"]["cpu_usage"].get("percpu_usage") or [1])
        cpu = round(cpu_d / sys_d * cpus * 100, 2) if cpu_d > 0 and sys_d > 0 else 0.0
        mem = s["memory_stats"]
        cache = mem.get("stats", {}).get("inactive_file", mem.get("stats", {}).get("cache", 0))
        used = max(mem.get("usage", 0) - cache, 0)
        limit = mem.get("limit", 0)
        return {"cpu_percent": cpu, "memory_used": used, "memory_limit": limit,
                "memory_percent": round(used / limit * 100, 2) if limit else None}
    except Exception as exc:  # stats can fail for containers that just stopped
        log.debug("stats failed: %s", exc)
        return {"cpu_percent": None, "memory_used": None, "memory_limit": None, "memory_percent": None}


def _describe(container) -> dict:
    attrs = container.attrs
    state = attrs.get("State", {})
    started = _parse_time(state.get("StartedAt"))
    uptime = None
    if container.status == "running" and started:
        uptime = int((datetime.now(timezone.utc) - started).total_seconds())
    ports = []
    for port, bindings in (attrs.get("NetworkSettings", {}).get("Ports") or {}).items():
        for b in bindings or []:
            ports.append(f"{b.get('HostPort')}->{port}")
    return {
        "id": container.short_id,
        "name": container.name,
        "image": attrs.get("Config", {}).get("Image", "unknown"),
        "status": container.status,
        "health": state.get("Health", {}).get("Status"),
        "uptime_seconds": uptime,
        "created": attrs.get("Created"),
        "restart_count": attrs.get("RestartCount", 0),
        "ports": ports,
    }


def list_containers(include_stats: bool = True) -> dict:
    control = bool(current_app.config.get("DOCKER_CONTROL_ENABLED"))
    try:
        client = _client()
    except Exception as exc:
        log.info("Docker unavailable: %s", exc.__class__.__name__)
        return {"available": False, "control_enabled": control, "containers": [],
                "summary": {"running": 0, "total": 0},
                "reason": "Docker socket not reachable from this app. See the README section "
                          "'Docker monitoring' to enable it.",
                "scope": "container"}
    try:
        containers = client.containers.list(all=True)
        items = [_describe(c) for c in containers]
        if include_stats:
            running = [c for c in containers if c.status == "running"][:MAX_STATS]
            with ThreadPoolExecutor(max_workers=5) as pool:
                stats = dict(zip([c.short_id for c in running], pool.map(_stats, running)))
            for item in items:
                item.update(stats.get(item["id"], {"cpu_percent": None, "memory_used": None,
                                                    "memory_limit": None, "memory_percent": None}))
        return {"available": True, "reason": None, "control_enabled": control, "containers": items,
                "summary": {"running": sum(1 for c in items if c["status"] == "running"), "total": len(items)},
                "scope": "container"}
    finally:
        client.close()


def control_container(container_id: str, action: str) -> dict:
    if action not in ALLOWED_ACTIONS:
        raise ValueError("Unsupported action.")
    if not current_app.config.get("DOCKER_CONTROL_ENABLED"):
        raise PermissionError("Container control is disabled (DOCKER_CONTROL_ENABLED=false).")
    client = _client()
    try:
        container = client.containers.get(container_id)
        own = socket.gethostname()
        if container.id.startswith(own) or container.short_id == own[:12]:
            raise PermissionError("Refusing to control the container this dashboard runs in.")
        getattr(container, action)()
        container.reload()
        return {"id": container.short_id, "name": container.name, "status": container.status}
    finally:
        client.close()
