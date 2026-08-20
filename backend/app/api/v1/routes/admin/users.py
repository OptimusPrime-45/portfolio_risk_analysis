"""``/admin/users`` - advisor and admin management, plus investor reassignment.

The delegation flag lives here. ``advisor_profiles.can_override_thresholds`` is
the single switch that decides whether an advisor may write investor-scope
thresholds at all (README section 17), so flipping it is a governance event and
lands in ``audit_logs`` like any other config write.

Users are never deleted. ``users.id`` is referenced by ``audit_logs``,
``rule_configs`` and ``insight_actions`` with ``ON DELETE RESTRICT`` precisely so
that governance history survives someone leaving the firm; deactivation is the
only supported off-boarding.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.constants import AuditAction, InsightStatus, Role
from app.core.dependencies import DbSession, client_ip, require_admin
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.security import hash_password
from app.models.insight import Insight
from app.models.investor import Investor
from app.models.user import AdvisorProfile, User
from app.schemas.admin import (
    AssignedInvestor,
    InvestorAssignment,
    InvestorAssignmentResult,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services import config_service as svc

router = APIRouter()


async def _investor_counts(db) -> dict[UUID, int]:
    stmt = (
        select(Investor.advisor_id, func.count(Investor.id))
        .where(Investor.is_active.is_(True))
        .group_by(Investor.advisor_id)
    )
    return {row[0]: row[1] for row in (await db.execute(stmt)).all()}


def _out(user: User, investor_count: int = 0) -> UserOut:
    profile = user.advisor_profile
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=svc._enum_value(user.role),
        phone=user.phone,
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        employee_code=profile.employee_code if profile else None,
        branch=profile.branch if profile else None,
        segment_focus=svc._enum_value(profile.segment_focus) if profile and profile.segment_focus else None,
        can_override_thresholds=bool(profile and profile.can_override_thresholds),
        investor_count=investor_count,
    )


def _audit_payload(user: User) -> dict:
    profile = user.advisor_profile
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "role": svc._enum_value(user.role),
        "phone": user.phone,
        "is_active": user.is_active,
        "employee_code": profile.employee_code if profile else None,
        "branch": profile.branch if profile else None,
        "segment_focus": (
            svc._enum_value(profile.segment_focus) if profile and profile.segment_focus else None
        ),
        "can_override_thresholds": bool(profile and profile.can_override_thresholds),
    }


async def _load_user(db, user_id: UUID) -> User:
    stmt = (
        select(User).options(selectinload(User.advisor_profile)).where(User.id == user_id)
    )
    user = (await db.execute(stmt)).scalars().first()
    if user is None:
        raise NotFoundError(f"User {user_id} not found")
    return user


@router.get("/users", response_model=list[UserOut], tags=["admin:users"])
async def list_users(
    db: DbSession,
    _admin=Depends(require_admin),
    role: Role | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    q: str | None = Query(default=None, description="Substring match on name or email."),
) -> list[UserOut]:
    """Advisors and admins, with each advisor's live book size."""
    stmt = (
        select(User)
        .options(selectinload(User.advisor_profile))
        .order_by(User.role, User.full_name)
    )
    if role is not None:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(User.full_name.ilike(pattern) | User.email.ilike(pattern))

    counts = await _investor_counts(db)
    return [_out(u, counts.get(u.id, 0)) for u in (await db.execute(stmt)).scalars().all()]


@router.get("/users/{user_id}", response_model=UserOut, tags=["admin:users"])
async def get_user(user_id: UUID, db: DbSession, _admin=Depends(require_admin)) -> UserOut:
    user = await _load_user(db, user_id)
    counts = await _investor_counts(db)
    return _out(user, counts.get(user.id, 0))


@router.post(
    "/users", response_model=UserOut, status_code=status.HTTP_201_CREATED, tags=["admin:users"]
)
async def create_user(
    payload: UserCreate,
    request: Request,
    db: DbSession,
    admin=Depends(require_admin),
) -> UserOut:
    """Create an advisor or admin.

    An advisor always gets an ``advisor_profiles`` row - the delegation flag has
    to live somewhere even when it is false - and ``employee_code`` defaults from
    the email local part when the caller does not supply one.
    """
    email = str(payload.email).lower().strip()
    clash = (await db.execute(select(User).where(User.email == email))).scalars().first()
    if clash is not None:
        raise ConflictError(f"A user with email '{email}' already exists")

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role=payload.role,
        phone=payload.phone,
        is_active=payload.is_active,
        created_by=admin.id,
    )
    db.add(user)
    await db.flush()

    if svc._enum_value(payload.role) == Role.ADVISOR.value:
        profile_in = payload.profile
        db.add(
            AdvisorProfile(
                user_id=user.id,
                employee_code=(
                    profile_in.employee_code if profile_in else email.split("@")[0].upper()
                ),
                branch=profile_in.branch if profile_in else None,
                segment_focus=profile_in.segment_focus if profile_in else None,
                can_override_thresholds=(
                    bool(profile_in.can_override_thresholds) if profile_in else False
                ),
            )
        )
        await db.flush()

    user = await _load_user(db, user.id)
    await svc.record_audit(
        db,
        actor=admin,
        action=AuditAction.USER_CREATED,
        entity_type="users",
        entity_id=user.id,
        before=None,
        after=_audit_payload(user),
        ip_address=client_ip(request),
    )
    await db.commit()

    user = await _load_user(db, user.id)
    return _out(user, 0)


@router.patch("/users/{user_id}", response_model=UserOut, tags=["admin:users"])
async def update_user(
    user_id: UUID,
    payload: UserUpdate,
    request: Request,
    db: DbSession,
    admin=Depends(require_admin),
) -> UserOut:
    """Activate/deactivate, edit contact details, or flip the delegation flag.

    ``can_override_thresholds`` is the switch behind
    ``require_threshold_override_permission``: with it off, this advisor's
    investor-scope threshold writes are refused at the dependency, not here.
    """
    user = await _load_user(db, user_id)
    before = _audit_payload(user)

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise ValidationError("No fields to update")

    if updates.get("is_active") is False and str(user.id) == str(admin.id):
        raise ValidationError("An admin cannot deactivate their own account")

    for field in ("full_name", "phone"):
        if updates.get(field) is not None:
            setattr(user, field, updates[field])
    if updates.get("is_active") is not None:
        user.is_active = bool(updates["is_active"])
    if updates.get("password"):
        user.password_hash = hash_password(updates["password"])

    profile_fields = {"branch", "segment_focus", "can_override_thresholds"}
    if profile_fields & {k for k, v in updates.items() if v is not None}:
        profile = user.advisor_profile
        if profile is None:
            if svc._enum_value(user.role) != Role.ADVISOR.value:
                raise ValidationError(
                    "Only advisors carry a profile, branch or delegation flag",
                    details={"role": svc._enum_value(user.role)},
                )
            profile = AdvisorProfile(
                user_id=user.id, employee_code=user.email.split("@")[0].upper()
            )
            db.add(profile)
            await db.flush()
        if updates.get("branch") is not None:
            profile.branch = updates["branch"]
        if updates.get("segment_focus") is not None:
            profile.segment_focus = updates["segment_focus"]
        if updates.get("can_override_thresholds") is not None:
            profile.can_override_thresholds = bool(updates["can_override_thresholds"])

    await db.flush()
    user = await _load_user(db, user_id)
    await svc.record_audit(
        db,
        actor=admin,
        action=AuditAction.USER_UPDATED,
        entity_type="users",
        entity_id=user.id,
        before=before,
        after=_audit_payload(user),
        ip_address=client_ip(request),
    )
    await db.commit()

    user = await _load_user(db, user_id)
    counts = await _investor_counts(db)
    return _out(user, counts.get(user.id, 0))


@router.post(
    "/users/{user_id}/investors",
    response_model=InvestorAssignmentResult,
    tags=["admin:users"],
)
async def assign_investors(
    user_id: UUID,
    payload: InvestorAssignment,
    request: Request,
    db: DbSession,
    admin=Depends(require_admin),
) -> InvestorAssignmentResult:
    """Move investors into this advisor's book.

    Reassignment is a governance event, not a data tidy-up: it changes who can
    see a client's insights and whose ``advisor``-scope thresholds apply to them.
    One audit row per investor, each naming the previous owner.
    """
    advisor = await _load_user(db, user_id)
    if svc._enum_value(advisor.role) != Role.ADVISOR.value:
        raise ValidationError(
            "Investors can only be assigned to an advisor",
            details={"role": svc._enum_value(advisor.role)},
        )
    if not advisor.is_active:
        raise ValidationError("Cannot assign investors to a deactivated advisor")

    investors = list(
        (await db.execute(select(Investor).where(Investor.id.in_(payload.investor_ids))))
        .scalars()
        .all()
    )
    found = {i.id for i in investors}
    missing = [str(i) for i in payload.investor_ids if i not in found]
    if missing:
        raise NotFoundError("Some investors were not found", details={"missing": missing})

    moved: list[AssignedInvestor] = []
    unchanged = 0
    ip = client_ip(request)
    for investor in investors:
        if investor.advisor_id == advisor.id:
            unchanged += 1
            continue
        previous = investor.advisor_id
        investor.advisor_id = advisor.id
        moved.append(
            AssignedInvestor(
                investor_id=investor.id,
                client_code=investor.client_code,
                full_name=investor.full_name,
                previous_advisor_id=previous,
            )
        )
        await svc.record_audit(
            db,
            actor=admin,
            action=AuditAction.INVESTOR_ASSIGNED,
            entity_type="investors",
            entity_id=investor.id,
            before={"advisor_id": str(previous), "client_code": investor.client_code},
            after={"advisor_id": str(advisor.id), "client_code": investor.client_code},
            ip_address=ip,
        )

    await db.commit()
    return InvestorAssignmentResult(
        advisor_id=advisor.id,
        advisor_name=advisor.full_name,
        reassigned_count=len(moved),
        unchanged_count=unchanged,
        reassigned=moved,
    )


@router.get("/users/{user_id}/investors", tags=["admin:users"])
async def list_advisor_investors(
    user_id: UUID, db: DbSession, _admin=Depends(require_admin)
) -> list[dict]:
    """The advisor's current book, with open-insight counts for the load view."""
    advisor = await _load_user(db, user_id)
    stmt = (
        select(Investor, func.count(Insight.id))
        .outerjoin(
            Insight,
            (Insight.investor_id == Investor.id) & (Insight.status == InsightStatus.OPEN),
        )
        .where(Investor.advisor_id == advisor.id)
        .group_by(Investor.id)
        .order_by(Investor.client_code)
    )
    return [
        {
            "investor_id": str(investor.id),
            "client_code": investor.client_code,
            "full_name": investor.full_name,
            "risk_category": svc._enum_value(investor.risk_category),
            "segment": svc._enum_value(investor.segment),
            "is_active": investor.is_active,
            "open_insights": open_count,
        }
        for investor, open_count in (await db.execute(stmt)).all()
    ]
