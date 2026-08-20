"""Configuration reads, mapped onto the plain-dict shape ``resolve_config`` wants.

``app.engine.config_resolver.resolve_config(rule_rows, scoring, investor, advisor_id)``
is pure: it never sees a SQLAlchemy row. ``rule_rows`` is the shape produced by
:func:`app.engine.defaults.default_rule_rows` --

    {"rule_code", "rule_definition_id", "rule_config_id", "scope_type",
     "scope_ref_key", "scope_ref_id", "params", "priority_weight",
     "min_opportunity_amount", "is_enabled", "version"}

so this module's only job is to turn ``rule_definitions`` + ``rule_configs`` into
exactly that, plus the ``ScoringSettings`` dataclass.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import ScopeType
from app.engine.contracts import ScoringSettings as EngineScoringSettings, SeverityBandDef
from app.engine.defaults import DEFAULT_SCORING_SETTINGS, DEFAULT_SEVERITY_BANDS
from app.models.config import (
    ModelPortfolio,
    RuleConfig,
    RuleDefinition,
    ScoringSettings,
    SeverityBand,
)
from app.models.investor import Investor


async def active_rule_definitions(db: AsyncSession) -> list[RuleDefinition]:
    stmt = (
        select(RuleDefinition)
        .where(RuleDefinition.is_active.is_(True))
        .order_by(RuleDefinition.code.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def rule_definition_by_code(db: AsyncSession, code: str) -> RuleDefinition | None:
    stmt = select(RuleDefinition).where(RuleDefinition.code == code)
    return (await db.execute(stmt)).scalar_one_or_none()


async def applicable_rule_configs(
    db: AsyncSession, investor: Investor, advisor_id: UUID | None = None
) -> list[RuleConfig]:
    """Every enabled config row that *could* apply to this investor.

    Precedence is the resolver's job; this only narrows the scope keys so an
    unrelated advisor's override never enters the merge.
    """
    advisor = advisor_id or investor.advisor_id
    risk = investor.risk_category
    risk_key = risk.value if hasattr(risk, "value") else str(risk)
    segment = investor.segment
    segment_key = segment.value if hasattr(segment, "value") else str(segment)

    stmt = (
        select(RuleConfig)
        .options(selectinload(RuleConfig.rule_definition))
        .where(
            RuleConfig.superseded_by_id.is_(None),
            or_(
                RuleConfig.scope_type == ScopeType.GLOBAL,
                (RuleConfig.scope_type == ScopeType.RISK_CATEGORY)
                & (RuleConfig.scope_ref_key == risk_key),
                (RuleConfig.scope_type == ScopeType.SEGMENT)
                & (RuleConfig.scope_ref_key == segment_key),
                (RuleConfig.scope_type == ScopeType.ADVISOR)
                & (RuleConfig.scope_ref_id == advisor),
                (RuleConfig.scope_type == ScopeType.INVESTOR)
                & (RuleConfig.scope_ref_id == investor.id),
            ),
        )
        .order_by(RuleConfig.version.asc(), RuleConfig.effective_from.asc())
    )
    return list((await db.execute(stmt)).scalars().unique().all())


def _scope_value(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value)


def to_rule_rows(
    definitions: list[RuleDefinition], configs: list[RuleConfig]
) -> list[dict[str, Any]]:
    """ORM rows -> the plain dicts ``resolve_config`` documents.

    A rule with no config row still contributes a ``global`` row carrying its
    ``default_params_json``, so a freshly seeded catalogue behaves the same as
    ``app.engine.defaults.default_rule_rows``.
    """
    by_definition = {d.id: d for d in definitions}
    active_codes = {d.code for d in definitions}
    rows: list[dict[str, Any]] = []
    has_global: set[str] = set()

    for config in configs:
        definition = by_definition.get(config.rule_definition_id) or config.rule_definition
        if definition is None or definition.code not in active_codes:
            continue
        scope_type = _scope_value(config.scope_type)
        if scope_type == ScopeType.GLOBAL.value:
            has_global.add(definition.code)
        rows.append(
            {
                "rule_code": definition.code,
                "rule_definition_id": definition.id,
                "rule_config_id": config.id,
                "scope_type": scope_type,
                "scope_ref_key": config.scope_ref_key,
                "scope_ref_id": config.scope_ref_id,
                "params": dict(config.params_json or {}),
                "priority_weight": config.priority_weight,
                "min_opportunity_amount": (
                    str(config.min_opportunity_amount)
                    if config.min_opportunity_amount is not None
                    else None
                ),
                "is_enabled": config.is_enabled,
                "version": config.version,
            }
        )

    for definition in definitions:
        if definition.code in has_global:
            continue
        rows.append(
            {
                "rule_code": definition.code,
                "rule_definition_id": definition.id,
                "rule_config_id": None,
                "scope_type": ScopeType.GLOBAL.value,
                "scope_ref_key": None,
                "scope_ref_id": None,
                "params": dict(definition.default_params_json or {}),
                "priority_weight": definition.default_priority_weight,
                "min_opportunity_amount": None,
                "is_enabled": True,
                "version": 1,
            }
        )
    return rows


async def severity_bands(db: AsyncSession) -> tuple[SeverityBandDef, ...]:
    stmt = select(SeverityBand).order_by(SeverityBand.sort_order.desc())
    rows = list((await db.execute(stmt)).scalars().all())
    if not rows:
        return DEFAULT_SEVERITY_BANDS
    return tuple(
        SeverityBandDef(
            name=row.name,
            min_score=Decimal(str(row.min_score)),
            max_score=Decimal(str(row.max_score)),
            health_deduction=Decimal(str(row.health_deduction)),
            colour_token=row.colour_token,
            sort_order=row.sort_order,
        )
        for row in rows
    )


async def scoring_settings(
    db: AsyncSession, investor: Investor | None = None
) -> EngineScoringSettings:
    """Active scoring weights + severity bands as the engine dataclass.

    Scoping mirrors the rule configs: the most specific active row wins, falling
    back to the README section 16 defaults when nothing is seeded.
    """
    stmt = (
        select(ScoringSettings)
        .where(ScoringSettings.is_active.is_(True))
        .order_by(ScoringSettings.created_at.desc())
    )
    rows = list((await db.execute(stmt)).scalars().all())
    bands = await severity_bands(db)

    chosen: ScoringSettings | None = None
    if rows:
        ranked = {
            ScopeType.GLOBAL.value: 0,
            ScopeType.RISK_CATEGORY.value: 1,
            ScopeType.SEGMENT.value: 2,
            ScopeType.ADVISOR.value: 3,
            ScopeType.INVESTOR.value: 4,
        }
        candidates = []
        for row in rows:
            scope = _scope_value(row.scope_type)
            if scope != ScopeType.GLOBAL.value:
                if investor is None:
                    continue
                if row.scope_ref_id not in {investor.id, investor.advisor_id}:
                    continue
            candidates.append((ranked.get(scope, 0), row))
        if candidates:
            candidates.sort(key=lambda pair: pair[0])
            chosen = candidates[-1][1]

    if chosen is None:
        base = DEFAULT_SCORING_SETTINGS
        return EngineScoringSettings(
            weight_breach=base.weight_breach,
            weight_amount=base.weight_amount,
            weight_rule=base.weight_rule,
            amount_normalisation_cap=base.amount_normalisation_cap,
            max_rule_priority_weight=base.max_rule_priority_weight,
            health_formula_version=base.health_formula_version,
            bands=bands,
        )

    return EngineScoringSettings(
        weight_breach=Decimal(str(chosen.weight_breach)),
        weight_amount=Decimal(str(chosen.weight_amount)),
        weight_rule=Decimal(str(chosen.weight_rule)),
        amount_normalisation_cap=Decimal(str(chosen.amount_normalisation_cap)),
        max_rule_priority_weight=DEFAULT_SCORING_SETTINGS.max_rule_priority_weight,
        health_formula_version=chosen.health_formula_version,
        bands=bands,
    )


async def model_portfolio(db: AsyncSession, model_portfolio_id: UUID) -> ModelPortfolio | None:
    stmt = (
        select(ModelPortfolio)
        .options(selectinload(ModelPortfolio.allocations))
        .where(ModelPortfolio.id == model_portfolio_id)
    )
    return (await db.execute(stmt)).scalar_one_or_none()
