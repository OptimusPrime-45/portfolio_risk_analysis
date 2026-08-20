import uuid
from typing import Annotated, List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import (
    get_current_user,
    get_db,
    require_investor_access,
    require_role,
)
from app.models.investor import Investor
from app.models.user import User
from app.schemas.investor import (
    InvestorCreate,
    InvestorDetailResponse,
    InvestorResponse,
    InvestorUpdate,
    RiskCategory,
    Segment,
)
from app.services.investor_service import InvestorService

router = APIRouter(prefix="/investors", tags=["Investors"])


@router.get("", response_model=List[InvestorResponse])
async def list_investors(
    current_user: Annotated[User, Depends(require_role(["advisor", "admin"]))],
    db: Annotated[AsyncSession, Depends(get_db)],
    search: Optional[str] = Query(None),
    segment: Optional[Segment] = Query(None),
    risk_category: Optional[RiskCategory] = Query(None),
):
    """
    List investors scoped to current advisor's book (or firm-wide for admins).
    """
    return await InvestorService.list_investors(
        db=db,
        current_user=current_user,
        search=search,
        segment=segment,
        risk_category=risk_category,
    )


@router.post("", response_model=InvestorResponse, status_code=status.HTTP_201_CREATED)
async def create_investor(
    data: InvestorCreate,
    current_user: Annotated[User, Depends(require_role(["advisor", "admin"]))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Create a new client investor and initialize primary portfolio container.
    """
    return await InvestorService.create_investor(
        db=db,
        data=data,
        current_user=current_user,
    )


@router.get("/{id}", response_model=InvestorDetailResponse)
async def get_investor_profile(
    investor: Annotated[Investor, Depends(require_investor_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Retrieve full investor profile + latest portfolio health score & AUM rollup.
    """
    return await InvestorService.get_investor_detail(db=db, investor=investor)


@router.patch("/{id}", response_model=InvestorResponse)
async def update_investor(
    data: InvestorUpdate,
    investor: Annotated[Investor, Depends(require_investor_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Update investor profile, risk category, objective, or target model portfolio.
    """
    return await InvestorService.update_investor(
        db=db,
        investor=investor,
        data=data,
    )