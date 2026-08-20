"""``/admin/model-portfolios`` - target asset mixes and their allocation bands.

A model portfolio is what ``ASSET_ALLOCATION_MISMATCH`` measures a client against,
so the validation here is not cosmetic: a model whose targets do not sum to 100
would make every rebalancing amount wrong. Both invariants from README 9.3 are
enforced on write and reported together, naming each offending asset class,
because the admin editor renders that list inline.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.constants import AuditAction, RiskCategory
from app.core.dependencies import DbSession, client_ip, require_admin
from app.core.exceptions import ConflictError, ValidationError
from app.models.config import ModelPortfolio
from app.models.investor import Investor
from app.schemas.admin import (
    ModelPortfolioCreate,
    ModelPortfolioOut,
    ModelPortfolioUpdate,
)
from app.services import config_service as svc

router = APIRouter()


async def _investor_counts(db) -> dict[UUID, int]:
    stmt = (
        select(Investor.model_portfolio_id, func.count(Investor.id))
        .where(Investor.model_portfolio_id.is_not(None))
        .group_by(Investor.model_portfolio_id)
    )
    return {row[0]: row[1] for row in (await db.execute(stmt)).all()}


def _out(model: ModelPortfolio, investor_count: int = 0) -> ModelPortfolioOut:
    payload = svc.model_portfolio_payload(model)
    payload["investor_count"] = investor_count
    return ModelPortfolioOut.model_validate(payload)


@router.get(
    "/model-portfolios", response_model=list[ModelPortfolioOut], tags=["admin:models"]
)
async def list_model_portfolios(
    db: DbSession,
    _admin=Depends(require_admin),
    risk_category: RiskCategory | None = Query(default=None),
    include_inactive: bool = Query(default=True),
) -> list[ModelPortfolioOut]:
    """Every model portfolio with its allocation bands and how many clients map to it."""
    stmt = (
        select(ModelPortfolio)
        .options(selectinload(ModelPortfolio.allocations))
        .order_by(ModelPortfolio.risk_category, ModelPortfolio.name)
    )
    if risk_category is not None:
        stmt = stmt.where(ModelPortfolio.risk_category == risk_category)
    if not include_inactive:
        stmt = stmt.where(ModelPortfolio.is_active.is_(True))

    counts = await _investor_counts(db)
    return [
        _out(model, counts.get(model.id, 0))
        for model in (await db.execute(stmt)).scalars().all()
    ]


@router.get(
    "/model-portfolios/{model_id}", response_model=ModelPortfolioOut, tags=["admin:models"]
)
async def get_model_portfolio(
    model_id: UUID, db: DbSession, _admin=Depends(require_admin)
) -> ModelPortfolioOut:
    model = await svc.load_model_portfolio(db, model_id)
    counts = await _investor_counts(db)
    return _out(model, counts.get(model.id, 0))


@router.post(
    "/model-portfolios",
    response_model=ModelPortfolioOut,
    status_code=status.HTTP_201_CREATED,
    tags=["admin:models"],
)
async def create_model_portfolio(
    payload: ModelPortfolioCreate,
    request: Request,
    db: DbSession,
    admin=Depends(require_admin),
) -> ModelPortfolioOut:
    """Create a model portfolio. Rejected with a 422 listing every bad band if
    ``Σ target_pct != 100`` or any band breaks ``min <= target <= max``."""
    existing = (
        await db.execute(select(ModelPortfolio).where(ModelPortfolio.name == payload.name))
    ).scalars().first()
    if existing is not None:
        raise ConflictError(
            f"A model portfolio named '{payload.name}' already exists",
            details={"model_portfolio_id": str(existing.id)},
        )

    bands = svc.validate_allocation_bands(payload.allocations)

    model = ModelPortfolio(
        name=payload.name,
        risk_category=payload.risk_category,
        description=payload.description,
        version=payload.version,
        is_active=payload.is_active,
        created_by=admin.id,
    )
    svc.replace_allocations(model, bands)
    db.add(model)
    await db.flush()

    await svc.record_audit(
        db,
        actor=admin,
        action=AuditAction.MODEL_PORTFOLIO_UPDATED,
        entity_type="model_portfolios",
        entity_id=model.id,
        before=None,
        after=svc.model_portfolio_payload(model),
        ip_address=client_ip(request),
    )
    await db.commit()

    model = await svc.load_model_portfolio(db, model.id)
    return _out(model, 0)


@router.put(
    "/model-portfolios/{model_id}", response_model=ModelPortfolioOut, tags=["admin:models"]
)
async def update_model_portfolio(
    model_id: UUID,
    payload: ModelPortfolioUpdate,
    request: Request,
    db: DbSession,
    admin=Depends(require_admin),
) -> ModelPortfolioOut:
    """Edit a model's name, mapping or bands.

    Replacing the bands bumps ``version`` and writes an audit row carrying the
    complete before/after band set: an ``ASSET_ALLOCATION_MISMATCH`` insight cites
    the model by name and version, so the two have to move together for the
    citation to stay honest.
    """
    model = await svc.load_model_portfolio(db, model_id)
    before = svc.model_portfolio_payload(model)

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise ValidationError("No fields to update")

    if updates.get("name") and updates["name"] != model.name:
        clash = (
            await db.execute(
                select(ModelPortfolio).where(
                    ModelPortfolio.name == updates["name"], ModelPortfolio.id != model.id
                )
            )
        ).scalars().first()
        if clash is not None:
            raise ConflictError(f"A model portfolio named '{updates['name']}' already exists")

    for field in ("name", "description", "risk_category", "is_active"):
        if field in updates and updates[field] is not None:
            setattr(model, field, updates[field])

    if updates.get("allocations") is not None:
        bands = svc.validate_allocation_bands(payload.allocations or [])
        svc.replace_allocations(model, bands)
        model.version = (model.version or 1) + 1

    await db.flush()
    await svc.record_audit(
        db,
        actor=admin,
        action=AuditAction.MODEL_PORTFOLIO_UPDATED,
        entity_type="model_portfolios",
        entity_id=model.id,
        before=before,
        after=svc.model_portfolio_payload(model),
        ip_address=client_ip(request),
    )
    await db.commit()

    model = await svc.load_model_portfolio(db, model_id)
    counts = await _investor_counts(db)
    return _out(model, counts.get(model.id, 0))
