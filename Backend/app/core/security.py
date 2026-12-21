"""Authentication helpers — JWT HS256 with short-lived access tokens."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from passlib.context import CryptContext

from app.core.config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
TokenKind = Literal["access", "refresh"]


def hash_password(password: str) -> str:
    if len(password.encode("utf-8")) > 72:
        raise ValueError("password too long for bcrypt")
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_token(
    subject: str,
    *,
    kind: TokenKind,
    extra: dict[str, Any] | None = None,
) -> str:
    settings = get_settings()
    if kind == "access":
        expire = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    else:
        expire = datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)

    payload: dict[str, Any] = {
        "sub": subject,
        "type": kind,
        "exp": expire,
        "iat": datetime.now(UTC),
    }
    if extra:
        # Prevent claim overwrite of critical fields
        for key in ("sub", "type", "exp", "iat"):
            extra.pop(key, None)
        payload.update(extra)
    key = settings.secret_key.get_secret_value()
    return jwt.encode(payload, key, algorithm=settings.algorithm)


def decode_token(token: str, *, expected_kind: TokenKind) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=[settings.algorithm],
            options={"require": ["exp", "iat", "sub", "type"]},
        )
    except jwt.PyJWTError as exc:
        raise ValueError("invalid token") from exc
    if payload.get("type") != expected_kind:
        raise ValueError("unexpected token kind")
    if not payload.get("sub"):
        raise ValueError("missing subject")
    return payload
