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
    InvestorListItemResponse,
    InvestorResponse,
    InvestorUpdate,
    KYCStatus,
    RiskCategory,
    Segment,
)
from app.services.investor_service import InvestorService

router = APIRouter(prefix="/investors", tags=["Investors"])


@router.get("", response_model=List[InvestorListItemResponse])
async def list_investors(
    current_user: Annotated[User, Depends(require_role(["advisor", "admin"]))],
    db: Annotated[AsyncSession, Depends(get_db)],
    search: Optional[str] = Query(None, description="Search by client code, name, or email"),
    advisor_id: Optional[uuid.UUID] = Query(None, description="Filter by assigned advisor ID (admin only)"),
    segment: Optional[Segment] = Query(None, description="Filter by investor segment: mass, affluent, HNI"),
    risk_category: Optional[RiskCategory] = Query(None, description="Filter by risk category: conservative, moderate, aggressive"),
    kyc_status: Optional[KYCStatus] = Query(None, description="Filter by KYC status: pending, verified, rejected"),
    limit: int = Query(50, ge=1, le=100, description="Page limit"),
    skip: int = Query(0, ge=0, description="Page offset"),
):
    """
    List investors scoped to current advisor's book (or firm-wide for admins),
    enriched with latest AUM, health score, open insights, and advisor details.
    """
    return await InvestorService.list_investors(
        db=db,
        current_user=current_user,
        search=search,
        advisor_id=advisor_id,
        segment=segment,
        risk_category=risk_category,
        kyc_status=kyc_status,
        limit=limit,
        skip=skip,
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