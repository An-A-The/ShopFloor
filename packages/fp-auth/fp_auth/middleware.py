"""Shared middleware and logging utilities for FactoryPulse services."""
import contextvars
import json
import logging
import sys
import time

_request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default=""
)


def get_request_id() -> str:
    """Return the request ID for the current async context (empty string if none)."""
    return _request_id_var.get()


def set_request_id(request_id: str) -> contextvars.Token:
    """Set the request ID for the current async context. Returns a reset token."""
    return _request_id_var.set(request_id)


class _JSONFormatter(logging.Formatter):
    """Emit log records as single-line JSON objects."""

    def __init__(self, service_name: str) -> None:
        super().__init__()
        self._service = service_name

    def format(self, record: logging.LogRecord) -> str:
        payload: dict = {
            "ts": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "service": self._service,
            "request_id": get_request_id(),
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_json_logging(service_name: str, level: str = "INFO") -> None:
    """Replace the root logger's handlers with a JSON formatter.

    Call once during service startup (e.g. in a FastAPI lifespan).
    Does nothing if a JSON handler is already installed (idempotent).
    """
    root = logging.getLogger()
    # Avoid double-installation when tests or hot-reload re-import main.
    if any(isinstance(h.formatter, _JSONFormatter) for h in root.handlers):
        return
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JSONFormatter(service_name))
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
