import uuid
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models.investor import Investor
from app.models.user import User
from app.schemas.investor_dashboard import InvestorDashboardResponse
from app.services.investor_dashboard_service import InvestorDashboardService

router = APIRouter(
    prefix="/investor",
    tags=["Investor Dashboard"],
)


@router.get(
    "/dashboard",
    response_model=InvestorDashboardResponse,
    summary="Get complete investment dashboard for investor",
)
async def get_investor_dashboard(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    investor_id: Optional[uuid.UUID] = Query(
        None,
        description="Optional investor ID for advisors/admins to preview client dashboard",
    ),
):
    """
    Retrieve comprehensive single-page investment dashboard.
    - Investors view their own investments automatically.
    - Advisors can view dashboards for investors in their book.
    - Admins can view any investor dashboard.
    """
    target_investor: Optional[Investor] = None

    if current_user.role == "investor":
        stmt = select(Investor).where(
            Investor.email == current_user.email,
            Investor.is_active.is_(True),
        )
        res = await db.execute(stmt)
        target_investor = res.scalar_one_or_none()

        if not target_investor:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No active investor profile linked to this user account.",
            )

    elif current_user.role in {"advisor", "admin"}:
        if investor_id:
            stmt = select(Investor).where(
                Investor.id == investor_id,
                Investor.is_active.is_(True),
            )
            res = await db.execute(stmt)
            target_investor = res.scalar_one_or_none()

            if not target_investor:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Investor not found.",
                )

            if current_user.role == "advisor" and target_investor.advisor_id != current_user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied: investor is not in your assigned book.",
                )
        else:
            # Pick first active investor in advisor's book or firm-wide for admin
            stmt = select(Investor).where(Investor.is_active.is_(True))
            if current_user.role == "advisor":
                stmt = stmt.where(Investor.advisor_id == current_user.id)
            stmt = stmt.order_by(Investor.full_name.asc()).limit(1)
            res = await db.execute(stmt)
            target_investor = res.scalar_one_or_none()

            if not target_investor:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No investors found.",
                )
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operation not permitted for this role.",
        )

    return await InvestorDashboardService.get_dashboard(db=db, investor=target_investor)
