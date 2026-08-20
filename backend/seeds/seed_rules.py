"""
Seed rule definitions, their risk-category-scoped configs, severity bands and
scoring settings.

Only the four rules implemented in the engine are seeded. Seeding a definition
whose plugin does not exist would leave a rule that appears in the admin
catalogue and silently never fires - analysis_service skips codes with no
registered class.
"""

import asyncio
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models.config import RuleConfig, RuleDefinition, ScoringSetting, SeverityBand
from seeds import demo_data as dd
from seeds._common import get_or_create_admin, log


async def _seed_definitions(db: AsyncSession) -> dict:
    result = await db.execute(select(RuleDefinition))
    existing = {r.code: r for r in result.scalars().all()}

    created = 0
    for spec in dd.RULE_DEFINITIONS:
        if spec["code"] in existing:
            continue
        definition = RuleDefinition(
            code=spec["code"],
            name=spec["name"],
            description=spec["description"],
            insight_type=spec["insight_type"],
            dimension=spec["dimension"],
            default_params_json=spec["default_params_json"],
            param_schema_json=spec["param_schema_json"],
            explanation_template=spec["explanation_template"],
            action_template=spec["action_template"],
            default_priority_weight=spec["default_priority_weight"],
            is_system=True,
            is_active=True,
        )
        db.add(definition)
        existing[spec["code"]] = definition
        created += 1

    await db.flush()
    log(f"rule definitions: {created} created")
    return existing


async def _seed_configs(db: AsyncSession, definitions: dict, actor_id) -> None:
    result = await db.execute(select(RuleConfig))
    existing = {
        (c.rule_definition_id, c.scope_type, c.scope_ref_key)
        for c in result.scalars().all()
    }

    now = datetime.now(timezone.utc)
    created = 0

    for spec in dd.rule_configs():
        definition = definitions.get(spec["rule_code"])
        if definition is None:
            continue
        key = (definition.id, spec["scope_type"], spec["scope_ref_key"])
        if key in existing:
            continue

        db.add(
            RuleConfig(
                rule_definition_id=definition.id,
                scope_type=spec["scope_type"],
                scope_ref_id=None,
                scope_ref_key=spec["scope_ref_key"],
                params_json=spec["params_json"],
                priority_weight=spec["priority_weight"],
                min_opportunity_amount=spec["min_opportunity_amount"],
                is_enabled=True,
                version=1,
                effective_from=now,
                created_by=actor_id,
            )
        )
        created += 1

    await db.flush()
    log(f"rule configs: {created} created")


async def _seed_severity_bands(db: AsyncSession) -> None:
    result = await db.execute(select(SeverityBand))
    existing = {b.name for b in result.scalars().all()}

    created = 0
    for spec in dd.SEVERITY_BANDS:
        if spec["name"] in existing:
            continue
        db.add(SeverityBand(**spec))
        created += 1

    await db.flush()
    log(f"severity bands: {created} created")


async def _seed_scoring_settings(db: AsyncSession) -> None:
    result = await db.execute(
        select(ScoringSetting).where(ScoringSetting.scope_type == "global")
    )
    if result.scalars().first():
        log("scoring settings: already present")
        return

    db.add(ScoringSetting(**dd.SCORING_SETTINGS, is_active=True))
    await db.flush()
    log("scoring settings: created")


async def run(db: AsyncSession) -> None:
    admin = await get_or_create_admin(db)
    definitions = await _seed_definitions(db)
    await _seed_configs(db, definitions, admin.id)
    await _seed_severity_bands(db)
    await _seed_scoring_settings(db)


async def main() -> None:
    async with AsyncSessionLocal() as db:
        await run(db)
        await db.commit()


if __name__ == "__main__":
    asyncio.run(main())
