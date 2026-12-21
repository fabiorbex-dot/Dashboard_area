"""FastAPI dependencies — auth context."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.security import decode_token

bearer = HTTPBearer(auto_error=True)
Role = Literal["admin", "ente", "privato", "viewer"]


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: str
    role: Role
    tenant_id: str


async def get_current_principal(
    creds: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
) -> Principal:
    try:
        payload = decode_token(creds.credentials, expected_kind="access")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid token",
        ) from exc

    role = payload.get("role")
    tenant_id = payload.get("tenant_id")
    if role not in ("admin", "ente", "privato", "viewer") or not tenant_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="incomplete claims")
    return Principal(user_id=str(payload["sub"]), role=role, tenant_id=str(tenant_id))


def require_roles(*roles: Role):
    async def _checker(
        principal: Annotated[Principal, Depends(get_current_principal)],
    ) -> Principal:
        if principal.role not in roles and principal.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="forbidden")
        return principal

    return _checker
