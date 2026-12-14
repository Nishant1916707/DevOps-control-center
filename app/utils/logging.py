"""Structured (JSON) logging in production, readable logging in development."""
import json
import logging
import sys


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_logging(app) -> None:
    root = logging.getLogger()
    if not any(getattr(h, "_dcc", False) for h in root.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler._dcc = True  # marker so we do not add duplicates
        handler.setFormatter(
            JsonFormatter()
            if app.config["LOG_JSON"]
            else logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        root.addHandler(handler)
    root.setLevel(app.config["LOG_LEVEL"])
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
