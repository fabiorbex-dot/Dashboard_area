"""Auth endpoints — users persisted in Database."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, get_current_principal
from app.core.logging_utils import get_logger
from app.core.security import create_token
from app.schemas.auth import LoginRequest, RefreshRequest, TokenResponse, UserPublic
from app.services import users as user_service
from db.session import get_session

router = APIRouter(prefix="/auth", tags=["auth"])
log = get_logger("dac.auth")


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TokenResponse:
    user = await user_service.authenticate(session, body.email, body.password)
    if user is None:
        log.warning("login_failed email=%s", body.email.lower())
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
    extra = {"role": user.role, "tenant_id": user.tenant_id}
    log.info("login_ok", extra={"user_id": str(user.id), "tenant_id": user.tenant_id})
    return TokenResponse(
        access_token=create_token(str(user.id), kind="access", extra=extra),
        refresh_token=create_token(str(user.id), kind="refresh", extra=extra),
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    body: RefreshRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TokenResponse:
    from app.core.security import decode_token

    try:
        payload = decode_token(body.refresh_token, expected_kind="refresh")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid token",
        ) from exc

    try:
        user_id = UUID(str(payload["sub"]))
    except (ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid token",
        ) from exc

    user = await user_service.get_user_by_id(session, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="user not found")
    extra = {"role": user.role, "tenant_id": user.tenant_id}
    return TokenResponse(
        access_token=create_token(str(user.id), kind="access", extra=extra),
        refresh_token=create_token(str(user.id), kind="refresh", extra=extra),
    )


@router.get("/me", response_model=UserPublic)
async def me(
    principal: Annotated[Principal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> UserPublic:
    user = await user_service.get_user_by_id(session, UUID(principal.user_id))
    if user is None or user.tenant_id != principal.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="user not found")
    return UserPublic(
        id=str(user.id),
        email=user.email,
        role=user.role,  # type: ignore[arg-type]
        tenant_id=user.tenant_id,
    )
