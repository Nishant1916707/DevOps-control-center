"""Small, dependency-free input validation helpers."""
import re
from urllib.parse import urlparse

SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


def clean_str(value, max_len: int) -> str:
    return str(value if value is not None else "").strip()[:max_len]


def valid_http_url(value: str) -> bool:
    try:
        p = urlparse(value)
    except ValueError:
        return False
    return p.scheme in {"http", "https"} and bool(p.netloc) and len(value) <= 255


def valid_path(value: str) -> bool:
    return value.startswith("/") and len(value) <= 200 and not re.search(r"\s", value)


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:80] or "app"
