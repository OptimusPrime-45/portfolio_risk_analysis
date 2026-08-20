"""``/auth`` — login, refresh rotation, session."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.dependencies import DbSession, get_current_user
from app.schemas.auth import LoginRequest, MeResponse, RefreshRequest, TokenResponse
from app.services import auth_service

router = APIRouter()


@router.post("/login", response_model=TokenResponse, summary="Issue a JWT pair")
async def login(payload: LoginRequest, db: DbSession) -> TokenResponse:
    return await auth_service.login(db, payload.email, payload.password)


@router.post("/refresh", response_model=TokenResponse, summary="Rotate the token pair")
async def refresh(payload: RefreshRequest, db: DbSession) -> TokenResponse:
    """A refresh token buys a **new pair**, never just a new access token."""
    return await auth_service.refresh(db, payload.refresh_token)


@router.get("/me", response_model=MeResponse, summary="Session, role and delegation flags")
async def me(db: DbSession, user=Depends(get_current_user)) -> MeResponse:
    return await auth_service.me(db, user)
