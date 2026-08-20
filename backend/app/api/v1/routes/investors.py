"""``/investors`` — the advisor's client book."""
from __future__ import annotations

from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from app.core.constants import AuditAction, Role
from app.core.dependencies import (
    DbSession,
    client_ip,
    get_current_user,
    require_any_role,
    require_investor_access,
)
from app.core.exceptions import ValidationError
from app.repositories import analysis_repo, investor_repo, portfolio_repo
from app.schemas.common import Page, PageParams
from app.schemas.investor import (
    InvestorCreate,
    InvestorDetail,
    InvestorListItem,
    InvestorOut,
    InvestorPortfolioBrief,
    InvestorUpdate,
    ModelPortfolioOut,
)
from app.services import audit_service

router = APIRouter()


def _base(investor) -> dict:
    return InvestorListItem.model_validate(investor).model_dump()


@router.get(
    "",
    response_model=Page[InvestorListItem],
    summary="List investors, scoped to the caller's book",
)
async def list_investors(
    db: DbSession,
    pagination: PageParams,
    search: Annotated[str | None, Query()] = None,
    risk_category: Annotated[str | None, Query()] = None,
    segment: Annotated[str | None, Query()] = None,
    is_active: Annotated[bool | None, Query()] = True,
    advisor_id: Annotated[UUID | None, Query()] = None,
    user=Depends(require_any_role),
) -> Page[InvestorListItem]:
    investors, total = await investor_repo.list_for_user(
        db,
        user,
        search=search,
        risk_category=risk_category,
        segment=segment,
        is_active=is_active,
        advisor_id=advisor_id,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    ids = [i.id for i in investors]
    runs = await investor_repo.latest_runs_by_investor(db, ids)
    open_counts = await investor_repo.open_insight_counts(db, ids)
    values = await investor_repo.portfolio_values(db, ids)
    names = await investor_repo.advisor_names(db, [i.advisor_id for i in investors])

    items = []
    for investor in investors:
        row = InvestorListItem.model_validate(investor)
        run = runs.get(investor.id)
        row.health_score = run.health_score if run else None
        row.last_analysed_at = run.completed_at if run else None
        row.open_insights_count = open_counts.get(investor.id, 0)
        row.total_current_value = values.get(investor.id, Decimal("0"))
        row.advisor_name = names.get(investor.advisor_id)
        row.model_portfolio_name = (
            investor.model_portfolio.name if investor.model_portfolio else None
        )
        items.append(row)
    return Page.build(items, total, pagination.page, pagination.page_size)


@router.post(
    "",
    response_model=InvestorDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Create a client",
)
async def create_investor(
    payload: InvestorCreate,
    db: DbSession,
    request: Request,
    user=Depends(require_any_role),
) -> InvestorDetail:
    role = user.role.value if hasattr(user.role, "value") else str(user.role)
    advisor_id = user.id
    if payload.advisor_id is not None:
        if role != Role.ADMIN.value and payload.advisor_id != user.id:
            # An advisor cannot file a client into someone else's book.
            raise ValidationError("Advisors may only create clients in their own book")
        advisor_id = payload.advisor_id

    data = payload.model_dump(exclude_none=True, exclude={"advisor_id"})
    data["advisor_id"] = advisor_id
    investor = await investor_repo.create(db, data)
    await audit_service.log(
        db,
        actor_user_id=user.id,
        action=AuditAction.INVESTOR_ASSIGNED.value,
        entity_type="investor",
        entity_id=investor.id,
        after={**data, "client_code": investor.client_code},
        ip=client_ip(request),
    )
    await db.commit()
    return await _detail(db, investor)


@router.get(
    "/{investor_id}",
    response_model=InvestorDetail,
    summary="Client profile plus the latest health score",
)
async def get_investor(
    db: DbSession, investor=Depends(require_investor_access)
) -> InvestorDetail:
    return await _detail(db, investor)


@router.patch(
    "/{investor_id}",
    response_model=InvestorDetail,
    summary="Update risk profile, segment or model portfolio",
)
async def update_investor(
    payload: InvestorUpdate,
    db: DbSession,
    request: Request,
    investor=Depends(require_investor_access),
    user=Depends(get_current_user),
) -> InvestorDetail:
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise ValidationError("No fields to update")
    before = {
        key: getattr(investor, key)
        for key in changes
        if hasattr(investor, key)
    }
    investor = await investor_repo.update(db, investor, changes)
    await audit_service.log(
        db,
        actor_user_id=user.id,
        action=AuditAction.USER_UPDATED.value,
        entity_type="investor",
        entity_id=investor.id,
        before=before,
        after=changes,
        ip=client_ip(request),
    )
    await db.commit()
    return await _detail(db, investor)


async def _detail(db, investor) -> InvestorDetail:
    base = InvestorOut.model_validate(investor).model_dump()
    detail = InvestorDetail(**base)
    runs = await investor_repo.latest_runs_by_investor(db, [investor.id])
    run = runs.get(investor.id)
    detail.health_score = run.health_score if run else None
    detail.last_analysed_at = run.completed_at if run else None
    detail.latest_analysis_run_id = run.id if run else None
    detail.open_insights_count = (
        await investor_repo.open_insight_counts(db, [investor.id])
    ).get(investor.id, 0)
    values = await investor_repo.portfolio_values(db, [investor.id])
    detail.total_current_value = values.get(investor.id, Decimal("0"))
    detail.advisor_name = (
        await investor_repo.advisor_names(db, [investor.advisor_id])
    ).get(investor.advisor_id)

    model = await investor_repo.model_portfolio_for(db, investor)
    if model is not None:
        detail.model_portfolio = ModelPortfolioOut.model_validate(model)
        detail.model_portfolio_name = model.name

    briefs = []
    for portfolio in await portfolio_repo.list_for_investor(db, investor.id):
        snapshot = await portfolio_repo.latest_snapshot(db, portfolio.id)
        briefs.append(
            InvestorPortfolioBrief(
                id=portfolio.id,
                name=portfolio.name,
                is_primary=portfolio.is_primary,
                latest_snapshot_id=snapshot.id if snapshot else None,
                as_of_date=snapshot.as_of_date if snapshot else None,
                total_current_value=(
                    snapshot.total_current_value if snapshot else Decimal("0")
                ),
                holdings_count=snapshot.holdings_count if snapshot else 0,
            )
        )
    detail.portfolios = briefs
    return detail
