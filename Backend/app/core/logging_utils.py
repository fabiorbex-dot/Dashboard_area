"""Structured logging with automatic secret redaction."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from app.core.secrets import redact_mapping, redact_text

_DEFAULT_LEVEL = logging.INFO


class RedactingFilter(logging.Filter):
    """Ensure message and extra fields never carry raw secrets."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = redact_mapping(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_text(a) if isinstance(a, str) else a for a in record.args
                )
        for key in list(record.__dict__.keys()):
            if key.startswith("_"):
                continue
            val = record.__dict__.get(key)
            if key.lower() in {"authorization", "password", "secret_key", "token"}:
                record.__dict__[key] = "[REDACTED]"
            elif isinstance(val, str):
                record.__dict__[key] = redact_text(val)
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in (
            "request_id",
            "tenant_id",
            "user_id",
            "job_id",
            "path",
            "method",
            "status",
            "duration_ms",
        ):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
            payload["exc"] = redact_text(payload["exc"])
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(*, level: str = "INFO", json_logs: bool = True) -> None:
    """Idempotent root logger setup for API and workers."""
    root = logging.getLogger()
    # Avoid duplicate handlers on reload
    if getattr(root, "_dac_configured", False):
        root.setLevel(_parse_level(level))
        return

    root.handlers.clear()
    root.setLevel(_parse_level(level))

    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(RedactingFilter())
    if json_logs:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
        )
    root.addHandler(handler)

    # Quiet noisy libs; never let urllib3 dump Authorization
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    root._dac_configured = True  # type: ignore[attr-defined]


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def _parse_level(level: str) -> int:
    return getattr(logging, level.upper(), _DEFAULT_LEVEL)
