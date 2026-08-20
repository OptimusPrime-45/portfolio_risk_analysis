"""Login, refresh rotation and the session payload (README 6.1 STEP 0)."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import Role
from app.core.exceptions import AuthenticationError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_password,
)
from app.models.investor import Investor
from app.models.user import User
from app.schemas.auth import MeResponse, TokenResponse, UserOut


async def _load_user(db: AsyncSession, user_id: UUID) -> User | None:
    stmt = (
        select(User)
        .options(selectinload(User.advisor_profile))
        .where(User.id == user_id)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def authenticate(db: AsyncSession, email: str, password: str) -> User:
    stmt = (
        select(User)
        .options(selectinload(User.advisor_profile))
        .where(func.lower(User.email) == email.strip().lower())
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    # Same message either way: a distinct "no such user" leaks the user list.
    if user is None or not verify_password(password, user.password_hash):
        raise AuthenticationError("Incorrect email or password")
    if not user.is_active:
        raise AuthenticationError("User account is disabled")
    return user


def issue_tokens(user: User) -> TokenResponse:
    role = user.role.value if hasattr(user.role, "value") else str(user.role)
    return TokenResponse(
        access_token=create_access_token(user.id, role),
        refresh_token=create_refresh_token(user.id, role),
        token_type="bearer",
        user=UserOut.model_validate(user),
    )


async def login(db: AsyncSession, email: str, password: str) -> TokenResponse:
    user = await authenticate(db, email, password)
    user.last_login_at = datetime.now(timezone.utc)
    await db.flush()
    tokens = issue_tokens(user)
    await db.commit()
    return tokens


async def refresh(db: AsyncSession, refresh_token: str) -> TokenResponse:
    """Rotate: a refresh token buys a brand-new pair, never just an access token."""
    payload = decode_token(refresh_token, "refresh")
    try:
        user_id = UUID(str(payload.get("sub")))
    except (TypeError, ValueError) as exc:
        raise AuthenticationError("Malformed token subject") from exc

    user = await _load_user(db, user_id)
    if user is None:
        raise AuthenticationError("User no longer exists")
    if not user.is_active:
        raise AuthenticationError("User account is disabled")
    return issue_tokens(user)


async def me(db: AsyncSession, user: User) -> MeResponse:
    role = user.role.value if hasattr(user.role, "value") else str(user.role)
    profile = getattr(user, "advisor_profile", None)

    stmt = select(func.count(Investor.id)).where(Investor.is_active.is_(True))
    if role != Role.ADMIN.value:
        stmt = stmt.where(Investor.advisor_id == user.id)
    investor_count = int((await db.execute(stmt)).scalar_one())

    return MeResponse(
        user=UserOut.model_validate(user),
        role=Role(role),
        can_override_thresholds=(
            True if role == Role.ADMIN.value else bool(profile and profile.can_override_thresholds)
        ),
        investor_count=investor_count,
    )
