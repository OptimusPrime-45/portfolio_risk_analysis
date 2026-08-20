"""``/portfolios`` — snapshots, summary, holdings, analyse trigger, overlap."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status

from app.core.constants import STALE_PRICE_DAYS, AuditAction, InsightStatus, TriggerType
from app.core.dependencies import DbSession, client_ip, get_current_user, require_any_role
from app.core.exceptions import NotFoundError
from app.engine.normalisation.lookthrough import fund_weight_map, overlap_pct
from app.models.batch import IngestionJob
from app.repositories import analysis_repo, insight_repo, investor_repo, portfolio_repo
from app.schemas.analysis import AnalyseRequest, AnalysisRunAccepted
from app.schemas.common import Page, PageParams
from app.schemas.holding import HoldingOut
from app.schemas.portfolio import (
    AllocationSlice,
    DataQualityOut,
    OverlapMatrixOut,
    OverlapPairOut,
    PortfolioOut,
    PortfolioSummaryOut,
    PortfolioTotals,
    SnapshotOut,
)
from app.services import analysis_service, audit_service
from app.workers.tasks import analyse_snapshot

router = APIRouter()


async def _snapshot_or_404(db, portfolio_id: UUID, snapshot_id: UUID | None):
    if snapshot_id is not None:
        snapshot = await portfolio_repo.get_snapshot(db, snapshot_id)
        if snapshot is None or snapshot.portfolio_id != portfolio_id:
            raise NotFoundError(f"Snapshot {snapshot_id} not found for this portfolio")
        return snapshot
    return await portfolio_repo.latest_snapshot(db, portfolio_id)


@router.get(
    "/{portfolio_id}/snapshots",
    response_model=list[SnapshotOut],
    summary="Snapshot history (immutable, newest first)",
)
async def list_snapshots(
    portfolio_id: UUID, db: DbSession, user=Depends(require_any_role)
) -> list[SnapshotOut]:
    portfolio = await portfolio_repo.get_scoped(db, portfolio_id, user)
    rows = await portfolio_repo.list_snapshots(db, portfolio.id)
    return [SnapshotOut.model_validate(r) for r in rows]


@router.get(
    "/{portfolio_id}/summary",
    response_model=PortfolioSummaryOut,
    summary="Totals, allocation views and data-quality flags",
)
async def portfolio_summary(
    portfolio_id: UUID,
    db: DbSession,
    snapshot_id: Annotated[UUID | None, Query()] = None,
    user=Depends(require_any_role),
) -> PortfolioSummaryOut:
    portfolio = await portfolio_repo.get_scoped(db, portfolio_id, user)
    investor = portfolio.investor
    snapshot = await _snapshot_or_404(db, portfolio.id, snapshot_id)

    out = PortfolioSummaryOut(
        portfolio=PortfolioOut.model_validate(portfolio),
        investor_id=investor.id,
        investor_name=investor.full_name,
        snapshot=SnapshotOut.model_validate(snapshot) if snapshot else None,
    )
    if snapshot is None:
        out.data_quality.notices = ["No portfolio data has been ingested yet."]
        return out

    invested = Decimal(str(snapshot.total_invested_value or 0))
    current = Decimal(str(snapshot.total_current_value or 0))
    out.totals = PortfolioTotals(
        total_invested_value=invested,
        total_current_value=current,
        total_unrealised_gain=Decimal(str(snapshot.total_unrealised_gain or 0)),
        absolute_return_pct=(
            ((current - invested) / invested * 100).quantize(Decimal("0.01"))
            if invested > 0
            else Decimal("0")
        ),
        cash_balance=Decimal(str(snapshot.cash_balance or 0)),
        holdings_count=snapshot.holdings_count,
        as_of_date=snapshot.as_of_date,
    )

    # -- allocation views -------------------------------------------------
    model = await investor_repo.model_portfolio_for(db, investor)
    bands = {
        (a.asset_class.value if hasattr(a.asset_class, "value") else str(a.asset_class)): a
        for a in (model.allocations if model else [])
    }
    allocation: dict[str, list[AllocationSlice]] = {}
    for metric in await portfolio_repo.metrics_for_snapshot(db, snapshot.id):
        dimension = (
            metric.dimension_type.value
            if hasattr(metric.dimension_type, "value")
            else str(metric.dimension_type)
        )
        row = AllocationSlice(
            dimension_type=dimension,
            dimension_value=metric.dimension_value,
            invested_value=metric.invested_value,
            current_value=metric.current_value,
            weight_pct=metric.weight_pct,
            holdings_count=metric.holdings_count,
        )
        if dimension == "asset_class" and metric.dimension_value in bands:
            band = bands[metric.dimension_value]
            row.model_min_pct = band.min_pct
            row.model_target_pct = band.target_pct
            row.model_max_pct = band.max_pct
            row.drift_pp = Decimal(str(metric.weight_pct)) - Decimal(str(band.target_pct))
        allocation.setdefault(dimension, []).append(row)
    for key in ("asset_class", "sector", "instrument", "sub_category", "amc"):
        allocation.setdefault(key, [])
    out.allocation = allocation

    # -- data quality ------------------------------------------------------
    holdings = await portfolio_repo.holdings_for_snapshot(db, snapshot.id)
    today = datetime.now(timezone.utc).date()
    stale = [h for h in holdings if (today - h.price_date).days > STALE_PRICE_DAYS]
    unmapped = [h for h in holdings if h.instrument and h.instrument.is_unmapped]
    no_cost = [h for h in holdings if h.avg_cost_price is None]
    ingestion_report = {}
    if snapshot.ingestion_job_id:
        job = await db.get(IngestionJob, snapshot.ingestion_job_id)
        ingestion_report = dict(job.error_report_json or {}) if job else {}

    quality = DataQualityOut(
        unmapped_instrument_count=len(unmapped),
        missing_cost_basis_count=len(no_cost),
        stale_price_count=len(stale),
        duplicate_rows_aggregated=int(ingestion_report.get("duplicate_rows_aggregated", 0) or 0),
        zero_value_portfolio=current <= 0,
        unclassified_holdings_count=len(
            [h for h in holdings if (h.asset_class_override or "").lower() == "unclassified"
             or (h.instrument and str(h.instrument.asset_class) == "unclassified")]
        ),
        stale_price_days=STALE_PRICE_DAYS,
        oldest_price_date=min((h.price_date for h in holdings), default=None),
    )
    notices = []
    if quality.zero_value_portfolio:
        notices.append(
            "Portfolio value is zero: percentage rules are skipped for this snapshot."
        )
    if quality.unmapped_instrument_count:
        notices.append(
            f"{quality.unmapped_instrument_count} unmapped instrument(s) are bucketed "
            f"as Unclassified and never assumed to be equity."
        )
    if quality.missing_cost_basis_count:
        notices.append(
            f"{quality.missing_cost_basis_count} holding(s) have no cost basis; "
            f"return-based rules are suppressed for them."
        )
    if quality.stale_price_count:
        notices.append(
            f"{quality.stale_price_count} holding(s) priced more than "
            f"{STALE_PRICE_DAYS} days ago."
        )
    if quality.duplicate_rows_aggregated:
        notices.append(
            f"{quality.duplicate_rows_aggregated} duplicate row(s) were aggregated at "
            f"ingestion rather than double counted."
        )
    quality.notices = notices
    quality.has_issues = bool(notices)
    out.data_quality = quality

    run = await analysis_repo.latest_for_portfolio(db, portfolio.id)
    if run is not None:
        out.latest_analysis_run_id = run.id
        out.health_score = run.health_score
    counts = await insight_repo.counts_by_status(db, [investor.id])
    out.open_insights_count = counts.get(investor.id, {}).get(InsightStatus.OPEN.value, 0)
    return out


@router.get(
    "/{portfolio_id}/holdings",
    response_model=Page[HoldingOut],
    summary="Normalised holdings (paginated)",
)
async def list_holdings(
    portfolio_id: UUID,
    db: DbSession,
    pagination: PageParams,
    snapshot_id: Annotated[UUID | None, Query()] = None,
    asset_class: Annotated[str | None, Query()] = None,
    search: Annotated[str | None, Query()] = None,
    user=Depends(require_any_role),
) -> Page[HoldingOut]:
    portfolio = await portfolio_repo.get_scoped(db, portfolio_id, user)
    snapshot = await _snapshot_or_404(db, portfolio.id, snapshot_id)
    if snapshot is None:
        return Page.build([], 0, pagination.page, pagination.page_size)
    rows, total = await portfolio_repo.paged_holdings(
        db,
        snapshot.id,
        offset=pagination.offset,
        limit=pagination.limit,
        asset_class=asset_class,
        search=search,
    )
    return Page.build(
        [HoldingOut.model_validate(r) for r in rows],
        total,
        pagination.page,
        pagination.page_size,
    )


@router.post(
    "/{portfolio_id}/analyse",
    response_model=AnalysisRunAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger an analysis run",
)
async def analyse(
    portfolio_id: UUID,
    request: Request,
    db: DbSession,
    background: BackgroundTasks,
    payload: AnalyseRequest | None = None,
    wait: Annotated[bool, Query(description="Run inline instead of in the background")] = False,
    user=Depends(require_any_role),
) -> AnalysisRunAccepted:
    """202 + ``run_id``; the UI polls ``GET /analysis-runs/{run_id}``.

    ``?wait=true`` runs it inline, which is what the integration tests and the
    scripted demo use so they do not have to poll.
    """
    payload = payload or AnalyseRequest()
    portfolio = await portfolio_repo.get_scoped(db, portfolio_id, user)
    snapshot = await _snapshot_or_404(db, portfolio.id, payload.snapshot_id)
    if snapshot is None:
        raise NotFoundError(
            "This portfolio has no snapshot to analyse; ingest holdings first"
        )

    await audit_service.log(
        db,
        actor_user_id=user.id,
        action=AuditAction.ANALYSIS_TRIGGERED.value,
        entity_type="portfolio_snapshot",
        entity_id=snapshot.id,
        after={"portfolio_id": portfolio.id, "trigger_type": payload.trigger_type},
        ip=client_ip(request),
    )
    await db.commit()

    if wait:
        run = await analysis_service.run_analysis(
            db, snapshot.id, user.id, trigger_type=payload.trigger_type
        )
        return AnalysisRunAccepted(
            run_id=run.id,
            status=run.status,
            portfolio_id=portfolio.id,
            snapshot_id=snapshot.id,
            config_fingerprint=run.config_fingerprint,
            message="Analysis complete",
        )

    # The run row is created here, not in the worker, so the 202 can hand back a
    # real run_id the UI can poll immediately.
    run = await analysis_repo.create_queued_run(
        db,
        portfolio_id=portfolio.id,
        snapshot_id=snapshot.id,
        triggered_by=user.id,
        trigger_type=payload.trigger_type,
    )
    await db.commit()
    background.add_task(
        analyse_snapshot, snapshot.id, user.id, payload.trigger_type.value, None, run.id
    )
    return AnalysisRunAccepted(
        run_id=run.id,
        status=run.status,
        portfolio_id=portfolio.id,
        snapshot_id=snapshot.id,
        message="Analysis queued",
    )


@router.get(
    "/{portfolio_id}/overlap",
    response_model=OverlapMatrixOut,
    summary="Pairwise fund overlap matrix (look-through)",
)
async def overlap(
    portfolio_id: UUID,
    db: DbSession,
    snapshot_id: Annotated[UUID | None, Query()] = None,
    user=Depends(require_any_role),
) -> OverlapMatrixOut:
    portfolio = await portfolio_repo.get_scoped(db, portfolio_id, user)
    snapshot = await _snapshot_or_404(db, portfolio.id, snapshot_id)
    if snapshot is None:
        return OverlapMatrixOut(
            portfolio_id=portfolio.id, note="No snapshot to analyse"
        )

    ctx, _investor_ctx, _investor = await analysis_service.build_contexts(db, snapshot)
    weights = fund_weight_map(ctx.fund_constituents)
    holdings_by_instrument = {
        str(h.instrument.id): h for h in ctx.holdings if str(h.instrument.id) in weights
    }
    funds = [
        {
            "instrument_id": str(h.instrument.id),
            "name": h.instrument.name,
            "current_value": h.current_value,
            "constituents": len(weights.get(str(h.instrument.id), {})),
        }
        for h in holdings_by_instrument.values()
    ]
    funds.sort(key=lambda f: -f["current_value"])

    pairs: list[OverlapPairOut] = []
    ids = [f["instrument_id"] for f in funds]
    for i, a_id in enumerate(ids):
        for b_id in ids[i + 1 :]:
            weights_a, weights_b = weights.get(a_id, {}), weights.get(b_id, {})
            if not weights_a or not weights_b:
                continue
            pct = overlap_pct(weights_a, weights_b)
            if pct <= 0:
                continue
            holding_a = holdings_by_instrument[a_id]
            holding_b = holdings_by_instrument[b_id]
            common = sorted(
                set(weights_a) & set(weights_b),
                key=lambda k: -min(weights_a[k], weights_b[k]),
            )
            smaller = min(holding_a.current_value, holding_b.current_value)
            pairs.append(
                OverlapPairOut(
                    fund_a_instrument_id=UUID(a_id),
                    fund_a_name=holding_a.instrument.name,
                    fund_b_instrument_id=UUID(b_id),
                    fund_b_name=holding_b.instrument.name,
                    overlap_pct=pct,
                    common_holdings_count=len(common),
                    overlapping_amount=(pct / Decimal(100) * smaller).quantize(
                        Decimal("0.01")
                    ),
                    common_holdings=[
                        {
                            "key": key,
                            "weight_a": weights_a[key],
                            "weight_b": weights_b[key],
                            "shared_weight": min(weights_a[key], weights_b[key]),
                        }
                        for key in common[:15]
                    ],
                )
            )
    pairs.sort(key=lambda p: -p.overlap_pct)
    return OverlapMatrixOut(
        portfolio_id=portfolio.id,
        snapshot_id=snapshot.id,
        funds=funds,
        pairs=pairs,
        max_overlap_pct=pairs[0].overlap_pct if pairs else None,
        note=None if pairs else "No look-through data for the funds in this portfolio",
    )
