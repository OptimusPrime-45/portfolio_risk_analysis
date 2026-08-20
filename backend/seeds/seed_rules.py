"""Seed the rule catalogue, the scoped default thresholds, and the scoring model.

Three tables, all from README section 16 via :mod:`app.engine.defaults` - the
numbers are never re-typed here, so the seeded database and the engine's unit
tests read the same source:

``rule_definitions``
    All ten rules from README 7.2, each with ``default_params_json``,
    ``param_schema_json`` (which is what renders the admin threshold form),
    explanation/action templates, a business priority weight, and
    ``is_system = true`` so they can be disabled but never deleted.

``rule_configs``
    The section 16 defaults at the scope that table's **Scope column** specifies.
    ``max_single_instrument_pct``, ``max_sector_pct``, ``max_amc_pct``,
    ``idle_cash_pct``, ``min_holdings``, ``equity_band`` and ``drift_tolerance_pp``
    are ``risk_category``-scoped (three rows each); ``idle_cash_amount`` and
    ``min_opportunity_amount`` are ``global``. Get that split wrong and the demo
    arithmetic moves.

``severity_bands`` / ``scoring_settings``
    The section 8 bands and the 0.40/0.40/0.20 weights behind ``priority_score``.
    They live here because the whole scoring model has to land in one atomic,
    repeatable step alongside the thresholds it grades.

Idempotent: a config whose live row already carries the intended values is left
alone, so re-running never inflates the version chain with no-op versions.
"""
from __future__ import annotations

import asyncio
import sys
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ScopeType, Severity
from app.engine.defaults import (
    DEFAULT_MIN_OPPORTUNITY_AMOUNT,
    DEFAULT_SEVERITY_BANDS,
    RULE_DEFINITIONS,
    default_rule_rows,
)
from app.engine.explain.templates import template_pair
from app.models.config import RuleConfig, RuleDefinition, ScoringSettings, SeverityBand
from seeds import detail, dec, seed_session, sid, step

__all__ = ["seed_rules", "seed_rule_definitions", "seed_rule_configs", "seed_scoring", "main"]


# ---------------------------------------------------------------------------
# rule_definitions
# ---------------------------------------------------------------------------
async def seed_rule_definitions(db: AsyncSession) -> dict[str, RuleDefinition]:
    """Upsert the ten system rules. Returns ``code -> RuleDefinition``."""
    out: dict[str, RuleDefinition] = {}
    created = updated = 0

    for code, spec in RULE_DEFINITIONS.items():
        explanation, action = template_pair(code)
        wanted: dict[str, Any] = {
            "code": code,
            "name": spec["name"],
            "description": spec.get("description"),
            "insight_type": spec["insight_type"],
            "dimension": spec["dimension"],
            "default_params_json": dict(spec["default_params_json"]),
            "param_schema_json": dict(spec["param_schema_json"]),
            "explanation_template": explanation,
            "action_template": action,
            "default_priority_weight": int(spec["default_priority_weight"]),
            "is_system": True,
            "is_active": True,
        }

        definition = await db.get(RuleDefinition, sid("rule_definition", code))
        if definition is None:
            # Fall back to the natural key: a rule may already exist from an
            # earlier, differently-keyed seed or from an admin's custom rule.
            definition = (
                await db.execute(select(RuleDefinition).where(RuleDefinition.code == code))
            ).scalars().first()

        if definition is None:
            definition = RuleDefinition(id=sid("rule_definition", code), **wanted)
            db.add(definition)
            created += 1
        else:
            changed = False
            for field, value in wanted.items():
                if getattr(definition, field) != value:
                    setattr(definition, field, value)
                    changed = True
            updated += int(changed)

        out[code] = definition

    await db.flush()
    detail(f"rule_definitions: {created} created, {updated} refreshed, {len(out)} total")
    return out


# ---------------------------------------------------------------------------
# rule_configs
# ---------------------------------------------------------------------------
def _same(config: RuleConfig, row: dict[str, Any], min_amount: Decimal | None) -> bool:
    """True when the live row already says exactly what the seed wants."""
    if dict(config.params_json or {}) != dict(row["params"]):
        return False
    if config.priority_weight != row["priority_weight"]:
        return False
    current_amount = dec(config.min_opportunity_amount) if config.min_opportunity_amount is not None else None
    if (current_amount is None) != (min_amount is None):
        return False
    if current_amount is not None and min_amount is not None and current_amount != min_amount:
        return False
    return bool(config.is_enabled) is True


async def seed_rule_configs(
    db: AsyncSession, definitions: dict[str, RuleDefinition], admin_id
) -> int:
    """Write the section 16 defaults at global and risk_category scope.

    ``default_rule_rows()`` already encodes the Scope column, so this loop only
    has to persist it. Version 1 rows carry deterministic ids; if a live row
    exists and disagrees, it is superseded properly through
    :func:`app.services.config_service.upsert_rule_config` rather than patched,
    because even a seed must not destructively update a threshold.
    """
    from app.services.config_service import find_current_config, upsert_rule_config

    class _SeedActor:
        """Stands in for the admin user on the audit trail."""

        id = admin_id
        role = "admin"
        advisor_profile = None

    actor = _SeedActor()
    written = skipped = superseded = 0

    for row in default_rule_rows():
        code = row["rule_code"]
        definition = definitions.get(code)
        if definition is None:
            continue

        scope = ScopeType(row["scope_type"])
        ref_key = row["scope_ref_key"]
        min_amount = (
            dec(row["min_opportunity_amount"])
            if row["min_opportunity_amount"] is not None
            else None
        )

        existing = await find_current_config(db, definition.id, scope.value, ref_key)
        if existing is not None:
            if _same(existing, row, min_amount):
                skipped += 1
                continue
            await upsert_rule_config(
                db,
                rule_code=code,
                actor=actor,
                scope_type=scope,
                scope_ref_key=ref_key,
                params=row["params"],
                priority_weight=row["priority_weight"],
                min_opportunity_amount=min_amount,
                note="Re-seeded from README section 16 defaults",
            )
            superseded += 1
            continue

        db.add(
            RuleConfig(
                id=sid("rule_config", f"{code}:{scope.value}:{ref_key or '-'}:v1"),
                rule_definition_id=definition.id,
                scope_type=scope,
                scope_ref_key=ref_key,
                scope_ref_id=None,
                params_json=dict(row["params"]),
                priority_weight=row["priority_weight"],
                min_opportunity_amount=min_amount,
                is_enabled=True,
                version=1,
                created_by=admin_id,
            )
        )
        written += 1

    await db.flush()
    detail(
        f"rule_configs: {written} created, {superseded} superseded with a new version, "
        f"{skipped} already current"
    )
    return written + superseded


# ---------------------------------------------------------------------------
# severity_bands + scoring_settings
# ---------------------------------------------------------------------------
async def seed_scoring(db: AsyncSession) -> None:
    """Section 8 severity bands and the priority-score weights."""
    from app.engine.defaults import DEFAULT_SCORING_WEIGHTS

    for band in DEFAULT_SEVERITY_BANDS:
        name = Severity(str(band.name))
        row = (
            await db.execute(select(SeverityBand).where(SeverityBand.name == name))
        ).scalars().first()
        if row is None:
            row = SeverityBand(id=sid("severity_band", name.value), name=name)
            db.add(row)
        row.min_score = band.min_score
        row.max_score = band.max_score
        row.health_deduction = band.health_deduction
        row.colour_token = band.colour_token
        row.sort_order = band.sort_order

    row = (
        await db.execute(
            select(ScoringSettings).where(
                ScoringSettings.scope_type == ScopeType.GLOBAL,
                ScoringSettings.is_active.is_(True),
            )
        )
    ).scalars().first()
    if row is None:
        row = ScoringSettings(id=sid("scoring_settings", "global"), scope_type=ScopeType.GLOBAL)
        db.add(row)
    row.weight_breach = dec(DEFAULT_SCORING_WEIGHTS["weight_breach"])
    row.weight_amount = dec(DEFAULT_SCORING_WEIGHTS["weight_amount"])
    row.weight_rule = dec(DEFAULT_SCORING_WEIGHTS["weight_rule"])
    row.amount_normalisation_cap = dec(DEFAULT_SCORING_WEIGHTS["amount_normalisation_cap"])
    row.health_formula_version = str(DEFAULT_SCORING_WEIGHTS["health_formula_version"])
    row.is_active = True

    await db.flush()
    detail(
        f"scoring: weights {row.weight_breach}/{row.weight_amount}/{row.weight_rule}, "
        f"cap {row.amount_normalisation_cap}, "
        f"{len(DEFAULT_SEVERITY_BANDS)} severity bands, "
        f"min_opportunity_amount {DEFAULT_MIN_OPPORTUNITY_AMOUNT}"
    )


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------
async def seed_rules(db: AsyncSession, admin_id) -> dict[str, RuleDefinition]:
    step("Seeding rule definitions, scoped thresholds and the scoring model")
    definitions = await seed_rule_definitions(db)
    await seed_rule_configs(db, definitions, admin_id)
    await seed_scoring(db)
    return definitions


async def _main() -> None:
    from seeds.seed_demo_investors import seed_users

    async with seed_session() as db:
        users = await seed_users(db)
        await seed_rules(db, users["admin"].id)


def main() -> None:
    asyncio.run(_main())


if __name__ == "__main__":
    sys.exit(main())
