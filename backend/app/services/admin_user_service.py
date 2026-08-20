import uuid
from typing import List, Optional
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import hash_password
from app.models.advisor_profile import AdvisorProfile
from app.models.investor import Investor
from app.models.user import User
from app.schemas.admin import (
    AdminAdvisorProfileResponse,
    AdminAdvisorUserResponse,
    AdminInvestorBrief,
    AdminUserCreateRequest,
)
from app.services.audit_service import AuditService


class AdminUserService:
    @staticmethod
    async def list_advisors(db: AsyncSession) -> List[AdminAdvisorUserResponse]:
        """
        List all advisors with their profiles and assigned investors.
        Never exposes password hashes.
        """
        stmt = (
            select(User)
            .options(
                selectinload(User.advisor_profile),
                selectinload(User.investors),
            )
            .where(User.role == "advisor")
            .order_by(User.full_name.asc())
        )
        result = await db.execute(stmt)
        users = result.scalars().all()

        response_items: List[AdminAdvisorUserResponse] = []
        for u in users:
            prof_resp = None
            if u.advisor_profile:
                prof_resp = AdminAdvisorProfileResponse(
                    employee_code=u.advisor_profile.employee_code,
                    branch=u.advisor_profile.branch,
                    segment_focus=u.advisor_profile.segment_focus,
                    can_override_thresholds=u.advisor_profile.can_override_thresholds,
                )

            inv_briefs = [
                AdminInvestorBrief(
                    id=inv.id,
                    client_code=inv.client_code,
                    full_name=inv.full_name,
                    risk_category=inv.risk_category,
                    segment=inv.segment,
                    is_active=inv.is_active,
                )
                for inv in (u.investors or [])
            ]

            response_items.append(
                AdminAdvisorUserResponse(
                    id=u.id,
                    email=u.email,
                    full_name=u.full_name,
                    role=u.role,
                    phone=u.phone,
                    is_active=u.is_active,
                    advisor_profile=prof_resp,
                    investors=inv_briefs,
                )
            )

        return response_items

    @staticmethod
    async def create_user(
        db: AsyncSession,
        data: AdminUserCreateRequest,
        actor_user_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> AdminAdvisorUserResponse:
        """
        Create a new advisor user and optionally reassign existing investors.
        """
        # Check email uniqueness
        stmt = select(User).where(User.email == data.email)
        existing = (await db.execute(stmt)).scalar_one_or_none()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"User with email '{data.email}' already exists",
            )

        # Check employee code uniqueness if creating an advisor
        if data.role == "advisor" and data.employee_code:
            code_stmt = select(AdvisorProfile).where(
                AdvisorProfile.employee_code == data.employee_code
            )
            existing_code = (await db.execute(code_stmt)).scalar_one_or_none()
            if existing_code:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Advisor with employee code '{data.employee_code}' already exists",
                )

        try:
            user_id = uuid.uuid4()
            new_user = User(
                id=user_id,
                email=data.email,
                password_hash=hash_password(data.password),
                full_name=data.full_name,
                role=data.role,
                phone=data.phone,
                is_active=True,
            )
            db.add(new_user)
            await db.flush()

            prof_resp = None
            if data.role == "advisor":
                advisor_profile = AdvisorProfile(
                    id=uuid.uuid4(),
                    user_id=new_user.id,
                    employee_code=data.employee_code or "ADV001",
                    branch=data.branch or "Mumbai",
                    segment_focus=data.segment_focus or "retail",
                    can_override_thresholds=data.can_override_thresholds,
                )
                db.add(advisor_profile)
                await db.flush()

                prof_resp = AdminAdvisorProfileResponse(
                    employee_code=advisor_profile.employee_code,
                    branch=advisor_profile.branch,
                    segment_focus=advisor_profile.segment_focus,
                    can_override_thresholds=advisor_profile.can_override_thresholds,
                )

            inv_briefs: List[AdminInvestorBrief] = []
            if data.reassign_investor_ids:
                for inv_id in data.reassign_investor_ids:
                    inv_stmt = select(Investor).where(Investor.id == inv_id)
                    inv = (await db.execute(inv_stmt)).scalar_one_or_none()
                    if not inv:
                        raise HTTPException(
                            status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Investor {inv_id} not found for assignment",
                        )
                    inv.advisor_id = new_user.id
                    inv_briefs.append(
                        AdminInvestorBrief(
                            id=inv.id,
                            client_code=inv.client_code,
                            full_name=inv.full_name,
                            risk_category=inv.risk_category,
                            segment=inv.segment,
                            is_active=inv.is_active,
                        )
                    )

            await AuditService.log_action(
                db=db,
                actor_user_id=actor_user_id,
                action="CREATE_USER",
                entity_type="user",
                entity_id=new_user.id,
                after_json={
                    "email": new_user.email,
                    "full_name": new_user.full_name,
                    "role": new_user.role,
                    "assigned_investor_count": len(inv_briefs),
                },
                ip_address=ip_address,
            )

            await db.commit()

            return AdminAdvisorUserResponse(
                id=new_user.id,
                email=new_user.email,
                full_name=new_user.full_name,
                role=new_user.role,
                phone=new_user.phone,
                is_active=new_user.is_active,
                advisor_profile=prof_resp,
                investors=inv_briefs,
            )
        except Exception:
            await db.rollback()
            raise
