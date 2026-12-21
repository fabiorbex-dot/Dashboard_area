"""Short-lived signed download tokens for report PDFs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt

from app.core.config import get_settings


def create_report_download_token(
    *,
    job_id: UUID,
    tenant_id: str,
    object_key: str,
) -> str:
    settings = get_settings()
    exp = datetime.now(UTC) + timedelta(seconds=settings.storage_signed_url_ttl_seconds)
    payload = {
        "sub": str(job_id),
        "type": "report_download",
        "tenant_id": tenant_id,
        "object_key": object_key,
        "exp": exp,
        "iat": datetime.now(UTC),
    }
    return jwt.encode(payload, settings.secret_key.get_secret_value(), algorithm=settings.algorithm)


def decode_report_download_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=[settings.algorithm],
            options={"require": ["exp", "iat", "sub", "type"]},
        )
    except jwt.PyJWTError as exc:
        raise ValueError("invalid download token") from exc
    if payload.get("type") != "report_download":
        raise ValueError("unexpected token type")
    if not payload.get("tenant_id") or not payload.get("object_key"):
        raise ValueError("incomplete download claims")
    # Basic object_key hygiene (full resolve happens at read time)
    key = str(payload["object_key"])
    if ".." in key or key.startswith("/") or "\\" in key:
        raise ValueError("invalid object key in token")
    return payload
