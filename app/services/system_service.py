"""Host metrics via psutil.

IMPORTANT: these are *host/VM* metrics as seen by the process running Flask.
Per-container metrics come from the Docker SDK (docker_service.py).
"""
import os
import platform
import socket
import time
from datetime import timedelta

import psutil

from ..extensions import db
from ..models import MonitoringSnapshot
from ..utils.timeutils import as_utc, utcnow

SNAPSHOT_MIN_INTERVAL = 10  # seconds
RETENTION = timedelta(hours=24)


def running_in_container() -> bool:
    return os.path.exists("/.dockerenv") or os.getenv("RENDER") == "true"


def host_metrics() -> dict:
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.abspath(os.sep))
    net = psutil.net_io_counters()
    uptime = int(time.time() - psutil.boot_time())
    load = os.getloadavg() if hasattr(os, "getloadavg") else None
    return {
        "scope": "host",
        "scope_note": "Measured by psutil for the machine / VM running this app. "
                      "Per-container metrics are on the Docker page.",
        "in_container": running_in_container(),
        "hostname": socket.gethostname(),
        "platform": f"{platform.system()} {platform.release()}",
        "cpu_percent": psutil.cpu_percent(interval=0.2),
        "cpu_count": psutil.cpu_count(logical=True),
        "load_average": [round(x, 2) for x in load] if load else None,
        "memory": {"percent": vm.percent, "used": vm.used, "total": vm.total, "available": vm.available},
        "disk": {"percent": disk.percent, "used": disk.used, "total": disk.total, "free": disk.free},
        "uptime_seconds": uptime,
        "network": {
            "bytes_sent": net.bytes_sent, "bytes_recv": net.bytes_recv,
            "packets_sent": net.packets_sent, "packets_recv": net.packets_recv,
            "errors_in": net.errin, "errors_out": net.errout,
        },
    }


def record_snapshot(metrics: dict) -> None:
    """Store a sample, at most once per SNAPSHOT_MIN_INTERVAL, and prune old rows."""
    last = MonitoringSnapshot.query.order_by(MonitoringSnapshot.created_at.desc()).first()
    now = utcnow()
    if last and (now - as_utc(last.created_at)).total_seconds() < SNAPSHOT_MIN_INTERVAL:
        return
    db.session.add(MonitoringSnapshot(
        cpu_percent=metrics["cpu_percent"], memory_percent=metrics["memory"]["percent"],
        disk_percent=metrics["disk"]["percent"],
        net_bytes_sent=metrics["network"]["bytes_sent"], net_bytes_recv=metrics["network"]["bytes_recv"],
    ))
    MonitoringSnapshot.query.filter(MonitoringSnapshot.created_at < now - RETENTION).delete()
    db.session.commit()


def history(minutes: int = 60, limit: int = 240) -> list[dict]:
    since = utcnow() - timedelta(minutes=minutes)
    rows = (MonitoringSnapshot.query.filter(MonitoringSnapshot.created_at >= since)
            .order_by(MonitoringSnapshot.created_at.desc()).limit(limit).all())
    return [r.to_dict() for r in reversed(rows)]
