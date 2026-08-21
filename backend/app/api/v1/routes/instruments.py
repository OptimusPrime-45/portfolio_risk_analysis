import uuid
from typing import Annotated, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user, get_db
from app.models.instrument import Instrument
from app.models.user import User
from app.schemas.instrument import (
    InstrumentCreate,
    InstrumentResponse,
    InstrumentSearchResponse,
)

router = APIRouter(prefix="/instruments", tags=["Instruments"])


@router.get("", response_model=InstrumentSearchResponse)
async def list_instruments(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    search: Optional[str] = Query(None, description="Search by name, scheme code, symbol, or ISIN"),
    asset_class: Optional[str] = Query(None, description="Filter by asset class (equity, debt, cash, hybrid, etc.)"),
    sector: Optional[str] = Query(None, description="Filter by sector"),
    limit: int = Query(50, ge=1, le=200),
    skip: int = Query(0, ge=0),
):
    """
    List and search available instruments for portfolio holding selection.
    """
    stmt = select(Instrument).where(Instrument.is_active.is_(True))

    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Instrument.name.ilike(term),
                Instrument.scheme_code.ilike(term),
                Instrument.symbol.ilike(term),
                Instrument.isin.ilike(term),
                Instrument.amc_or_issuer.ilike(term),
            )
        )

    if asset_class:
        stmt = stmt.where(Instrument.asset_class.ilike(asset_class.strip()))

    if sector:
        stmt = stmt.where(Instrument.sector.ilike(sector.strip()))

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total_res = await db.execute(count_stmt)
    total = total_res.scalar_one() or 0

    stmt = stmt.order_by(Instrument.name.asc()).offset(skip).limit(limit)
    res = await db.execute(stmt)
    items = list(res.scalars().all())

    return InstrumentSearchResponse(
        items=[InstrumentResponse.model_validate(i) for i in items],
        total=total,
    )


@router.post("", response_model=InstrumentResponse, status_code=status.HTTP_201_CREATED)
async def create_custom_instrument(
    data: InstrumentCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """
    Create a new instrument (e.g. custom stock or unlisted fund) to hold in a portfolio.
    """
    instrument = Instrument(
        id=uuid.uuid4(),
        name=data.name,
        isin=data.isin,
        scheme_code=data.scheme_code,
        symbol=data.symbol,
        instrument_type=data.instrument_type.lower(),
        asset_class=data.asset_class.lower(),
        sub_category=data.sub_category,
        sector=data.sector,
        amc_or_issuer=data.amc_or_issuer,
        currency="INR",
        is_active=True,
    )
    db.add(instrument)
    await db.commit()
    await db.refresh(instrument)
    return InstrumentResponse.model_validate(instrument)
