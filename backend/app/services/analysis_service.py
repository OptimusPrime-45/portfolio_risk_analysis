"""The pipeline conductor: ORM rows in, engine dataclasses through, rows out.

This is the only place where the two worlds touch. ``app/engine/**`` never sees a
session; ``app/models/**`` never sees a dataclass.

Sequence (README 6.1 + 6.2):

1. load snapshot + holdings + instruments + investor + model portfolio + look-through
2. build ``PortfolioContext`` / ``InvestorContext``
3. map ``rule_definitions`` / ``rule_configs`` / ``scoring_settings`` / ``severity_bands``
   onto the resolver's plain-dict shape and call ``resolve_config``
4. create ``analysis_runs`` (running) and call ``run_pipeline``
5. persist ``portfolio_metrics`` (upsert), ``insights``, ``insight_holdings``
6. mark the run ``success`` -- or ``failed`` with a message. Never leave it running.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    AssetClass,
    Dimension,
    InstrumentType,
    RiskCategory,
    RunStatus,
    Segment,
    TriggerType,
)
from app.core.exceptions import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.engine.config_resolver import resolve_config
from app.engine.contracts import (
    ZERO,
    AllocationBand,
    EngineConfig,
    EngineResult,
    FundConstituent,
    HoldingRow,
    InstrumentRef,
    InvestorContext,
    ModelPortfolioRef,
    PortfolioContext,
)
from app.engine.pipeline import run_pipeline
from app.models.analysis import AnalysisRun
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio, PortfolioSnapshot
from app.repositories import analysis_repo, config_repo, investor_repo, portfolio_repo
from app.services import insight_service

logger = get_logger(__name__)

__all__ = [
    "run_analysis",
    "build_contexts",
    "build_engine_config",
    "load_snapshot",
]


def _enum(value: Any, enum_cls, default):
    if isinstance(value, enum_cls):
        return value
    try:
        return enum_cls(str(value))
    except (ValueError, TypeError):
        return default


# ---------------------------------------------------------------------------
# ORM -> engine
# ---------------------------------------------------------------------------
def _instrument_ref(holding: Holding) -> InstrumentRef:
    instrument = holding.instrument
    return InstrumentRef(
        id=instrument.id,
        name=instrument.name,
        instrument_type=_enum(
            instrument.instrument_type, InstrumentType, InstrumentType.EQUITY
        ),
        asset_class=_enum(instrument.asset_class, AssetClass, AssetClass.UNCLASSIFIED),
        isin=instrument.isin,
        sub_category=instrument.sub_category,
        sector=instrument.sector,
        industry=instrument.industry,
        amc_or_issuer=instrument.amc_or_issuer,
        benchmark_name=instrument.benchmark_name,
        is_unmapped=bool(instrument.is_unmapped),
    )


def _holding_row(holding: Holding) -> HoldingRow:
    return HoldingRow(
        id=holding.id,
        instrument=_instrument_ref(holding),
        units=Decimal(str(holding.units)),
        current_price=Decimal(str(holding.current_price)),
        current_value=Decimal(str(holding.current_value)),
        invested_value=Decimal(str(holding.invested_value or 0)),
        avg_cost_price=(
            Decimal(str(holding.avg_cost_price))
            if holding.avg_cost_price is not None
            else None
        ),
        price_date=holding.price_date,
        holding_since=holding.holding_since,
        folio_number=holding.folio_number,
        asset_class_override=holding.asset_class_override,
        sector_override=holding.sector_override,
    )


def _uninvested_cash(snapshot: PortfolioSnapshot, holdings: list[Holding]) -> Decimal:
    """The cash that is *not* already a holding row.

    ``portfolio_snapshots.cash_balance`` is the denormalised total of every cash
    line (the data contract says ingestion totals cash rows into it), but the
    engine adds ``ctx.cash_balance`` on top of the holdings when it computes
    portfolio value. Passing the denormalised figure straight through would
    count the savings balance twice and break the demo arithmetic, so subtract
    the part that is already represented as a holding.
    """
    declared = Decimal(str(snapshot.cash_balance or 0))
    as_holdings = sum(
        (
            Decimal(str(h.current_value))
            for h in holdings
            if _enum(h.instrument.instrument_type, InstrumentType, None) is InstrumentType.CASH
            or (h.asset_class_override or "").lower() == AssetClass.CASH.value
        ),
        Decimal("0"),
    )
    remainder = declared - as_holdings
    return remainder if remainder > ZERO else ZERO


async def load_snapshot(db: AsyncSession, snapshot_id: UUID) -> PortfolioSnapshot:
    snapshot = await portfolio_repo.get_snapshot(db, snapshot_id)
    if snapshot is None:
        raise NotFoundError(f"Snapshot {snapshot_id} not found")
    return snapshot


async def build_contexts(
    db: AsyncSession, snapshot: PortfolioSnapshot
) -> tuple[PortfolioContext, InvestorContext, Investor]:
    """Load everything one run reads and hand back pure dataclasses."""
    portfolio = await db.get(Portfolio, snapshot.portfolio_id)
    if portfolio is None:
        raise NotFoundError(f"Portfolio {snapshot.portfolio_id} not found")
    investor = await db.get(Investor, portfolio.investor_id)
    if investor is None:
        raise NotFoundError(f"Investor {portfolio.investor_id} not found")

    holdings = await portfolio_repo.holdings_for_snapshot(db, snapshot.id)

    # Fund look-through only for the funds actually held.
    fund_ids = [
        h.instrument_id
        for h in holdings
        if _enum(h.instrument.instrument_type, InstrumentType, None)
        in {InstrumentType.MUTUAL_FUND, InstrumentType.ETF}
    ]
    constituents = await portfolio_repo.fund_constituents(db, fund_ids)

    ctx = PortfolioContext(
        snapshot_id=snapshot.id,
        portfolio_id=snapshot.portfolio_id,
        as_of_date=snapshot.as_of_date,
        holdings=[_holding_row(h) for h in holdings],
        cash_balance=_uninvested_cash(snapshot, holdings),
        total_invested_value=Decimal(str(snapshot.total_invested_value or 0)),
        total_current_value=Decimal(str(snapshot.total_current_value or 0)),
        total_unrealised_gain=Decimal(str(snapshot.total_unrealised_gain or 0)),
        fund_constituents=[
            FundConstituent(
                fund_instrument_id=c.fund_instrument_id,
                underlying_name=c.underlying_name,
                weight_pct=Decimal(str(c.weight_pct)),
                underlying_isin=c.underlying_isin,
                underlying_instrument_id=c.underlying_instrument_id,
                sector=c.sector,
            )
            for c in constituents
        ],
    )

    model = await investor_repo.model_portfolio_for(db, investor)
    model_ref = None
    if model is not None:
        model_ref = ModelPortfolioRef(
            id=model.id,
            name=model.name,
            risk_category=_enum(model.risk_category, RiskCategory, RiskCategory.MODERATE),
            version=model.version,
            bands=tuple(
                AllocationBand(
                    asset_class=_enum(a.asset_class, AssetClass, AssetClass.UNCLASSIFIED),
                    min_pct=Decimal(str(a.min_pct)),
                    target_pct=Decimal(str(a.target_pct)),
                    max_pct=Decimal(str(a.max_pct)),
                )
                for a in sorted(model.allocations, key=lambda a: str(a.asset_class))
            ),
        )

    investor_ctx = InvestorContext(
        id=investor.id,
        full_name=investor.full_name,
        risk_category=_enum(investor.risk_category, RiskCategory, RiskCategory.MODERATE),
        segment=_enum(investor.segment, Segment, Segment.MASS),
        advisor_id=investor.advisor_id,
        client_code=investor.client_code,
        age_band=str(investor.age_band) if investor.age_band else None,
        investment_objective=(
            str(investor.investment_objective) if investor.investment_objective else None
        ),
        investment_horizon_years=investor.investment_horizon_years,
        model_portfolio=model_ref,
    )
    return ctx, investor_ctx, investor


async def build_engine_config(
    db: AsyncSession, investor: Investor, investor_ctx: InvestorContext
) -> EngineConfig:
    """STEP 4: ORM config rows -> ``resolve_config``'s plain dicts -> EngineConfig."""
    definitions = await config_repo.active_rule_definitions(db)
    if not definitions:
        raise ValidationError(
            "No active rule definitions are configured; seed the rule catalogue "
            "before running an analysis",
            details={"hint": "POST /api/v1/admin/rules or run the seed script"},
        )
    configs = await config_repo.applicable_rule_configs(db, investor)
    rule_rows = config_repo.to_rule_rows(definitions, configs)
    scoring = await config_repo.scoring_settings(db, investor)
    return resolve_config(
        rule_rows, scoring, investor_ctx, advisor_id=investor.advisor_id
    )


# ---------------------------------------------------------------------------
# engine -> ORM
# ---------------------------------------------------------------------------
def _resolved_config_payload(config: EngineConfig) -> dict[str, Any]:
    from app.services.audit_service import jsonable

    return jsonable(
        {
            "fingerprint": config.fingerprint,
            "rules": {
                code: {
                    "params": cfg.params,
                    "param_sources": cfg.param_sources,
                    "priority_weight": cfg.priority_weight,
                    "min_opportunity_amount": cfg.min_opportunity_amount,
                    "is_enabled": cfg.is_enabled,
                    "source_scope": cfg.source_scope,
                    "config_version": cfg.config_version,
                }
                for code, cfg in sorted(config.rules.items())
            },
            "scoring": {
                "weight_breach": config.scoring.weight_breach,
                "weight_amount": config.scoring.weight_amount,
                "weight_rule": config.scoring.weight_rule,
                "amount_normalisation_cap": config.scoring.amount_normalisation_cap,
                "health_formula_version": config.scoring.health_formula_version,
            },
        }
    )


def run_summary(result: EngineResult, config: EngineConfig) -> dict[str, Any]:
    """The engine detail the run row cannot hold in a column, for the API."""
    from app.services.audit_service import jsonable

    return jsonable(
        {
            "health": (
                {
                    "score": result.health.score,
                    "total_deduction": result.health.total_deduction,
                    "formula_version": result.health.formula_version,
                    "components": result.health.components,
                }
                if result.health
                else None
            ),
            "data_quality": result.data_quality.as_dict(),
            "suppressed": [
                {
                    "rule_code": f.rule_code,
                    "dimension": str(f.dimension),
                    "dimension_value": f.dimension_value,
                    "observed_value": f.observed_value,
                    "threshold_value": f.threshold_value,
                    "affected_amount": f.affected_amount,
                    "suppression_reason": f.suppression_reason,
                }
                for f in result.suppressed
            ],
            "rule_errors": {
                k: v for k, v in result.rule_errors.items() if not k.endswith("::traceback")
            },
            "resolved_config": _resolved_config_payload(config),
        }
    )


#: Run-level engine detail, keyed by run id. The schema has no column for it and
#: adding one is another agent's migration, so it is cached in-process and
#: rebuilt on demand from the run's snapshot when the cache misses.
_RUN_DETAIL: dict[str, dict[str, Any]] = {}
_RUN_DETAIL_LIMIT = 256


def cache_run_detail(run_id: UUID, payload: dict[str, Any]) -> None:
    if len(_RUN_DETAIL) >= _RUN_DETAIL_LIMIT:
        for key in list(_RUN_DETAIL)[: _RUN_DETAIL_LIMIT // 2]:
            _RUN_DETAIL.pop(key, None)
    _RUN_DETAIL[str(run_id)] = payload


def get_run_detail(run_id: UUID) -> dict[str, Any] | None:
    return _RUN_DETAIL.get(str(run_id))


async def resolve_run_detail(db: AsyncSession, run: AnalysisRun) -> dict[str, Any]:
    """Run detail from the cache, else recomputed from the immutable snapshot.

    Snapshots never change, so replaying the engine over the same snapshot is
    reproducible by construction. What *can* have moved on is the config, so the
    recomputed payload is stamped with the fingerprint it actually used and a
    ``recomputed`` flag; the persisted insights stay the source of truth for
    everything the run row already stores.
    """
    cached = get_run_detail(run.id)
    if cached is not None:
        return cached
    try:
        snapshot = await load_snapshot(db, run.snapshot_id)
        ctx, investor_ctx, investor = await build_contexts(db, snapshot)
        config = await build_engine_config(db, investor, investor_ctx)
        result = run_pipeline(ctx, investor_ctx, config, now=datetime.now(timezone.utc))
    except Exception as exc:  # detail is a nicety; never fail the status call
        logger.warning("Could not recompute detail for run %s: %s", run.id, exc)
        return {"recomputed": False, "detail_unavailable": str(exc)}
    payload = run_summary(result, config)
    payload["recomputed"] = True
    payload["recomputed_fingerprint"] = config.fingerprint
    payload["config_fingerprint_matches_run"] = config.fingerprint == run.config_fingerprint
    cache_run_detail(run.id, payload)
    return payload


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
async def run_analysis(
    db: AsyncSession,
    snapshot_id: UUID,
    triggered_by: UUID,
    trigger_type: TriggerType = TriggerType.MANUAL,
    batch_run_id: UUID | None = None,
    existing_run_id: UUID | None = None,
) -> AnalysisRun:
    """Run the whole pipeline for one snapshot and persist everything.

    ``existing_run_id`` adopts the placeholder row a 202 already handed to the
    UI, so a queued run never becomes a second orphaned row.
    """
    started = time.perf_counter()
    snapshot = await load_snapshot(db, snapshot_id)

    try:
        ctx, investor_ctx, investor = await build_contexts(db, snapshot)
        config = await build_engine_config(db, investor, investor_ctx)
    except Exception as exc:
        # A queued run must not be left sitting in `queued` forever.
        if existing_run_id is not None:
            await db.rollback()
            run = await db.get(AnalysisRun, existing_run_id)
            if run is not None:
                run.status = RunStatus.FAILED
                run.error_message = f"{type(exc).__name__}: {exc}"[:2000]
                run.completed_at = datetime.now(timezone.utc)
                await db.commit()
                return run
        raise

    run = None
    if existing_run_id is not None:
        run = await db.get(AnalysisRun, existing_run_id)
    if run is None:
        run = await analysis_repo.create_run(
            db,
            portfolio_id=snapshot.portfolio_id,
            snapshot_id=snapshot.id,
            triggered_by=triggered_by,
            trigger_type=trigger_type,
            config_fingerprint=config.fingerprint,
            batch_run_id=batch_run_id,
        )
    else:
        run.config_fingerprint = config.fingerprint
        run.status = RunStatus.RUNNING
        run.started_at = datetime.now(timezone.utc)
        await db.flush()
    await db.commit()
    run_id = run.id

    try:
        result = run_pipeline(ctx, investor_ctx, config, now=datetime.now(timezone.utc))
    except Exception as exc:
        logger.exception("Engine failed for run %s", run_id)
        await db.rollback()
        run = await db.get(AnalysisRun, run_id)
        if run is not None:
            run.status = RunStatus.FAILED
            run.error_message = f"{type(exc).__name__}: {exc}"[:2000]
            run.completed_at = datetime.now(timezone.utc)
            run.duration_ms = int((time.perf_counter() - started) * 1000)
            await db.commit()
        return run  # type: ignore[return-value]

    try:
        run = await db.get(AnalysisRun, run_id)
        await portfolio_repo.upsert_metrics(db, snapshot.id, result.metrics)
        await insight_service.persist_run_insights(
            db, run=run, investor=investor, result=result
        )

        run.status = RunStatus.SUCCESS
        run.insights_count = result.insights_count
        run.total_amount_at_risk = Decimal(str(result.total_amount_at_risk))
        run.total_opportunity_amount = Decimal(str(result.total_opportunity_amount))
        run.health_score = (
            Decimal(str(result.health.score)) if result.health is not None else None
        )
        run.completed_at = datetime.now(timezone.utc)
        run.duration_ms = result.duration_ms or int((time.perf_counter() - started) * 1000)
        run.error_message = None
        await db.commit()
    except Exception as exc:
        logger.exception("Persistence failed for run %s", run_id)
        await db.rollback()
        run = await db.get(AnalysisRun, run_id)
        if run is not None:
            run.status = RunStatus.FAILED
            run.error_message = f"{type(exc).__name__}: {exc}"[:2000]
            run.completed_at = datetime.now(timezone.utc)
            run.duration_ms = int((time.perf_counter() - started) * 1000)
            await db.commit()
        return run  # type: ignore[return-value]

    cache_run_detail(run_id, run_summary(result, config))
    return run


async def run_for_investor(
    db: AsyncSession,
    investor_id: UUID,
    triggered_by: UUID,
    trigger_type: TriggerType = TriggerType.BATCH,
    batch_run_id: UUID | None = None,
) -> AnalysisRun | None:
    """Analyse an investor's latest snapshot; ``None`` when they have no data."""
    snapshot = await portfolio_repo.latest_snapshot_for_investor(db, investor_id)
    if snapshot is None:
        return None
    return await run_analysis(
        db,
        snapshot.id,
        triggered_by,
        trigger_type=trigger_type,
        batch_run_id=batch_run_id,
    )


def dimension_of(value: Any) -> Dimension:
    return _enum(value, Dimension, Dimension.PORTFOLIO)
