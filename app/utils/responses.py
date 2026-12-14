"""One JSON envelope for every API response."""
from flask import jsonify

from .timeutils import iso, utcnow


def success(data=None, status: int = 200, meta: dict | None = None):
    body = {
        "status": "success",
        "data": data,
        "meta": {"timestamp": iso(utcnow()), **(meta or {})},
    }
    return jsonify(body), status


def error_response(code: str, message: str, status: int, details=None):
    body = {
        "status": "error",
        "error": {"code": code, "message": message},
        "meta": {"timestamp": iso(utcnow())},
    }
    if details:
        body["error"]["details"] = details
    return jsonify(body), status
