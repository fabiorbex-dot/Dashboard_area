"""Secret handling helpers — mask for logs/diagnostics, never echo raw values."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from pydantic import SecretStr

REDACTED = "[REDACTED]"
_REDACTED = REDACTED

# Bearer / JWT-ish / common key material
_SENSITIVE_ASSIGN = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|secret_key|api[_-]?key|token|authorization|"
    r"access_token|refresh_token|client_secret|private_key)\b\s*([:=])\s*([^\s&,;\"']+)"
)
_BEARER = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9\-._~+/]+=*")
_JWT = re.compile(r"\beyJ[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+")


def reveal(value: SecretStr | str | None) -> str:
    """Extract secret string only at trust boundaries that need the raw value."""
    if value is None:
        return ""
    if isinstance(value, SecretStr):
        return value.get_secret_value()
    return value


def mask_secret(value: str | SecretStr | None, *, keep_tail: int = 0) -> str:
    if value is None:
        return _REDACTED
    raw = reveal(value) if isinstance(value, SecretStr) else value
    if not raw:
        return _REDACTED
    if keep_tail > 0 and len(raw) > keep_tail:
        return f"{_REDACTED}…{raw[-keep_tail:]}"
    return _REDACTED


def mask_url_credentials(url: str | SecretStr | None) -> str:
    """Strip userinfo password from URL-like strings for safe logging."""
    if url is None:
        return _REDACTED
    raw = reveal(url) if isinstance(url, SecretStr) else url
    try:
        parts = urlsplit(raw)
    except ValueError:
        return _REDACTED
    if not parts.scheme or not parts.netloc:
        return raw if "://" not in raw else _REDACTED
    netloc = parts.netloc
    if "@" in netloc:
        userinfo, hostport = netloc.rsplit("@", 1)
        user = userinfo.split(":", 1)[0]
        netloc = f"{user}:{_REDACTED}@{hostport}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def redact_text(text: str) -> str:
    """Redact secrets embedded in free-form log messages."""
    if not text:
        return text
    out = _SENSITIVE_ASSIGN.sub(lambda m: f"{m.group(1)}{m.group(2)}{_REDACTED}", text)
    out = _BEARER.sub(rf"\1 {_REDACTED}", out)
    out = _JWT.sub(_REDACTED, out)
    return out


def redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Shallow/deep-ish redact of common sensitive keys in structured extras."""
    sensitive_keys = {
        "password",
        "passwd",
        "pwd",
        "secret",
        "secret_key",
        "api_key",
        "apikey",
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "client_secret",
        "private_key",
        "database_url",
        "redis_url",
    }
    result: dict[str, Any] = {}
    for key, value in data.items():
        lk = key.lower()
        if lk in sensitive_keys or lk.endswith("_password") or lk.endswith("_secret"):
            result[key] = _REDACTED
        elif isinstance(value, SecretStr):
            result[key] = _REDACTED
        elif isinstance(value, dict):
            result[key] = redact_mapping(value)
        elif isinstance(value, str) and ("://" in value and "@" in value):
            result[key] = mask_url_credentials(value)
        elif isinstance(value, str):
            result[key] = redact_text(value)
        else:
            result[key] = value
    return result
