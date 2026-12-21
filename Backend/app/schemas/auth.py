"""Auth request/response schemas."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

# Allow local/dev domains (e.g. example.local) rejected by strict EmailStr
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(value: str) -> str:
    email = value.strip().lower()
    if not _EMAIL_RE.match(email) or len(email) > 254:
        raise ValueError("invalid email")
    return email


AppEmail = Annotated[str, AfterValidator(_normalize_email)]


class LoginRequest(BaseModel):
    email: AppEmail
    password: str = Field(min_length=8, max_length=72)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"  # OAuth2 scheme name, not a secret


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20)


class UserPublic(BaseModel):
    id: str
    email: AppEmail
    role: Literal["admin", "ente", "privato", "viewer"]
    tenant_id: str
