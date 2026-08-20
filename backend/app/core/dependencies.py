"""FastAPI dependencies: session, current user, role guard, ownership guard.

README section 4 is explicit that the API is the source of truth for
authorisation and the Next.js route guard is convenience only. Everything that
enforces a permission lives here.
"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends, Header, Path, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import Role
from app.core.exceptions import AuthenticationError, NotFoundError, PermissionDeniedError
from app.core.security import decode_token
from app.db.session import get_db

DbSession = Annotated[AsyncSession, Depends(get_db)]


def _extract_token(authorization: str | None, cookie_token: str | None) -> str:
    """Accept either an Authorization header or the httpOnly cookie the BFF sets."""
    if authorization:
        scheme, _, param = authorization.partition(" ")
        if scheme.lower() != "bearer" or not param:
            raise AuthenticationError("Authorization header must be 'Bearer <token>'")
        return param
    if cookie_token:
        return cookie_token
    raise AuthenticationError("Not authenticated")


async def get_current_user(
    db: DbSession,
    authorization: Annotated[str | None, Header()] = None,
    access_token: Annotated[str | None, Cookie()] = None,
):
    """Resolve the JWT to a live, active user row."""
    from app.models.user import User  # local import keeps this module import-cheap

    token = _extract_token(authorization, access_token)
    payload = decode_token(token, "access")
    try:
        user_id = UUID(str(payload.get("sub")))
    except (TypeError, ValueError) as exc:
        raise AuthenticationError("Malformed token subject") from exc

    result = await db.execute(
        select(User).options(selectinload(User.advisor_profile)).where(User.id == user_id)
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise AuthenticationError("User no longer exists")
    if not user.is_active:
        raise AuthenticationError("User account is disabled")
    return user


CurrentUser = Annotated[object, Depends(get_current_user)]


def require_role(*roles: Role):
    """Dependency factory: 403 unless the caller holds one of these roles."""
    allowed = {r.value if isinstance(r, Role) else str(r) for r in roles}

    async def _guard(user=Depends(get_current_user)):
        role = user.role.value if hasattr(user.role, "value") else str(user.role)
        if role not in allowed:
            raise PermissionDeniedError(
                f"This endpoint requires role {' or '.join(sorted(allowed))}",
                details={"required": sorted(allowed), "actual": role},
            )
        return user

    return _guard


require_admin = require_role(Role.ADMIN)
require_advisor = require_role(Role.ADVISOR)
require_any_role = require_role(Role.ADVISOR, Role.ADMIN)


def _is_admin(user) -> bool:
    role = user.role.value if hasattr(user.role, "value") else str(user.role)
    return role == Role.ADMIN.value


async def require_investor_access(
    db: DbSession,
    investor_id: Annotated[UUID, Path()],
    user=Depends(get_current_user),
):
    """Advisors reach only their own book; admins read across the firm.

    Returns the investor so routes do not have to re-fetch it.
    """
    from app.repositories import investor_repo

    return await investor_repo.get_scoped(db, investor_id, user)


async def require_investor_write_access(
    investor=Depends(require_investor_access),
    user=Depends(get_current_user),
):
    """Insight actions and ingestion are advisor-owned; admins are read-only there
    (README section 4: admin acknowledge/dismiss is marked read-only)."""
    if _is_admin(user):
        raise PermissionDeniedError(
            "Admins have read-only access to advisor workflow actions",
            details={"investor_id": str(investor.id)},
        )
    return investor


def can_override_thresholds(user) -> bool:
    """Advisors may set investor-scoped overrides only when delegated
    (README section 17, Governance)."""
    if _is_admin(user):
        return True
    profile = getattr(user, "advisor_profile", None)
    return bool(profile and profile.can_override_thresholds)


async def require_threshold_override_permission(user=Depends(get_current_user)):
    if not can_override_thresholds(user):
        raise PermissionDeniedError(
            "Threshold overrides are not delegated to this advisor",
            details={"needs": "advisor_profiles.can_override_thresholds"},
        )
    return user


def client_ip(request: Request) -> str | None:
    """Best-effort caller IP for the audit trail."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None
