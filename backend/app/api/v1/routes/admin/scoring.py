"""``/admin/scoring`` - priority-score weights, normalisation cap, severity bands.

These four numbers sit behind every severity label in the product::

    priority_score = 100 x ( w_breach.breach_norm
                           + w_amount.amount_norm
                           + w_rule.rule_norm )

so the weights must sum to 1 or the score stops being a 0-100 scale, and the
severity bands must tile 0-100 without gaps or overlaps or a score could land in
no band at all. Both are enforced here rather than trusted to the console.
"""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Request

from app.core.constants import AuditAction, ScopeType, Severity
from app.core.dependencies import DbSession, client_ip, require_admin
from app.core.exceptions import ValidationError
from app.models.config import ScoringSettings, SeverityBand
from app.schemas.admin import (
    ScoringSettingsOut,
    ScoringSettingsUpdate,
    SeverityBandOut,
)
from app.services import config_service as svc

router = APIRouter()

ZERO = Decimal("0")
WEIGHT_TOLERANCE = Decimal("0.01")


def _band_out(band: SeverityBand) -> SeverityBandOut:
    return SeverityBandOut(
        id=band.id,
        name=svc._enum_value(band.name),
        min_score=band.min_score,
        max_score=band.max_score,
        health_deduction=band.health_deduction,
        colour_token=band.colour_token,
        sort_order=band.sort_order,
    )


async def _current(db) -> ScoringSettingsOut:
    from sqlalchemy import select

    row = await svc.get_active_scoring_settings(db)
    bands = list(
        (await db.execute(select(SeverityBand).order_by(SeverityBand.sort_order.desc())))
        .scalars()
        .all()
    )
    if row is None:
        # Nothing seeded yet: report the section 16 defaults so the editor still
        # renders, rather than 404-ing on a fresh database.
        from app.engine.defaults import DEFAULT_SCORING_SETTINGS

        return ScoringSettingsOut(
            scope_type=ScopeType.GLOBAL,
            weight_breach=DEFAULT_SCORING_SETTINGS.weight_breach,
            weight_amount=DEFAULT_SCORING_SETTINGS.weight_amount,
            weight_rule=DEFAULT_SCORING_SETTINGS.weight_rule,
            amount_normalisation_cap=DEFAULT_SCORING_SETTINGS.amount_normalisation_cap,
            health_formula_version=DEFAULT_SCORING_SETTINGS.health_formula_version,
            severity_bands=[
                SeverityBandOut(
                    name=svc._enum_value(b.name),
                    min_score=b.min_score,
                    max_score=b.max_score,
                    health_deduction=b.health_deduction,
                    colour_token=b.colour_token,
                    sort_order=b.sort_order,
                )
                for b in DEFAULT_SCORING_SETTINGS.bands
            ],
            weights_total=(
                DEFAULT_SCORING_SETTINGS.weight_breach
                + DEFAULT_SCORING_SETTINGS.weight_amount
                + DEFAULT_SCORING_SETTINGS.weight_rule
            ),
        )

    total = (
        svc._dec(row.weight_breach) + svc._dec(row.weight_amount) + svc._dec(row.weight_rule)
    )
    return ScoringSettingsOut(
        id=row.id,
        scope_type=svc._enum_value(row.scope_type),
        weight_breach=row.weight_breach,
        weight_amount=row.weight_amount,
        weight_rule=row.weight_rule,
        amount_normalisation_cap=row.amount_normalisation_cap,
        health_formula_version=row.health_formula_version,
        is_active=row.is_active,
        severity_bands=[_band_out(b) for b in bands],
        weights_total=total,
    )


def _validate_weights(breach: Decimal, amount: Decimal, rule: Decimal) -> None:
    total = breach + amount + rule
    if abs(total - Decimal("1")) > WEIGHT_TOLERANCE:
        raise ValidationError(
            "Priority-score weights must sum to 1.00",
            details={
                "weight_breach": str(breach),
                "weight_amount": str(amount),
                "weight_rule": str(rule),
                "total": str(total),
            },
        )


def _validate_bands(bands) -> None:
    """Bands must cover 0-100 exactly once: no gaps, no overlaps, all four labels."""
    problems: list[dict] = []
    names = [svc._enum_value(b.name) for b in bands]
    missing = {s.value for s in Severity} - set(names)
    if missing:
        problems.append({"problem": "missing severity bands", "missing": sorted(missing)})
    if len(names) != len(set(names)):
        problems.append({"problem": "duplicate severity bands", "names": names})

    ordered = sorted(bands, key=lambda b: svc._dec(b.min_score))
    for band in ordered:
        if svc._dec(band.min_score) > svc._dec(band.max_score):
            problems.append(
                {
                    "severity": svc._enum_value(band.name),
                    "problem": "min_score must be <= max_score",
                }
            )
    for lower, upper in zip(ordered, ordered[1:]):
        gap = svc._dec(upper.min_score) - svc._dec(lower.max_score)
        if gap > Decimal("1"):
            problems.append(
                {
                    "problem": "gap between bands leaves scores unclassified",
                    "between": [svc._enum_value(lower.name), svc._enum_value(upper.name)],
                    "from": str(lower.max_score),
                    "to": str(upper.min_score),
                }
            )
        if gap <= ZERO:
            problems.append(
                {
                    "problem": "bands overlap",
                    "between": [svc._enum_value(lower.name), svc._enum_value(upper.name)],
                }
            )
    if ordered:
        if svc._dec(ordered[0].min_score) > ZERO:
            problems.append({"problem": "lowest band must start at 0"})
        if svc._dec(ordered[-1].max_score) < Decimal("100"):
            problems.append({"problem": "highest band must reach 100"})

    if problems:
        raise ValidationError("Severity bands are invalid", details={"problems": problems})


@router.get("/scoring", response_model=ScoringSettingsOut, tags=["admin:scoring"])
async def get_scoring(db: DbSession, _admin=Depends(require_admin)) -> ScoringSettingsOut:
    """Active weights, normalisation cap and the severity band table."""
    return await _current(db)


@router.put("/scoring", response_model=ScoringSettingsOut, tags=["admin:scoring"])
async def update_scoring(
    payload: ScoringSettingsUpdate,
    request: Request,
    db: DbSession,
    admin=Depends(require_admin),
) -> ScoringSettingsOut:
    """Update the weights, the cap and/or the severity bands.

    Every changed number lands in ``audit_logs`` with before/after: a severity
    label that moves for reasons other than the portfolio changing has to be
    traceable to whoever moved the goalposts.
    """
    from sqlalchemy import select

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise ValidationError("No fields to update")

    before = (await _current(db)).model_dump()

    row = await svc.get_active_scoring_settings(db)
    if row is None:
        from app.engine.defaults import DEFAULT_SCORING_SETTINGS

        row = ScoringSettings(
            scope_type=ScopeType.GLOBAL,
            weight_breach=DEFAULT_SCORING_SETTINGS.weight_breach,
            weight_amount=DEFAULT_SCORING_SETTINGS.weight_amount,
            weight_rule=DEFAULT_SCORING_SETTINGS.weight_rule,
            amount_normalisation_cap=DEFAULT_SCORING_SETTINGS.amount_normalisation_cap,
            health_formula_version=DEFAULT_SCORING_SETTINGS.health_formula_version,
            is_active=True,
        )
        db.add(row)
        await db.flush()

    breach = svc._dec(updates.get("weight_breach"), svc._dec(row.weight_breach))
    amount = svc._dec(updates.get("weight_amount"), svc._dec(row.weight_amount))
    rule = svc._dec(updates.get("weight_rule"), svc._dec(row.weight_rule))
    if updates.get("weight_breach") is not None:
        breach = svc._dec(updates["weight_breach"])
    if updates.get("weight_amount") is not None:
        amount = svc._dec(updates["weight_amount"])
    if updates.get("weight_rule") is not None:
        rule = svc._dec(updates["weight_rule"])
    _validate_weights(breach, amount, rule)

    row.weight_breach = breach
    row.weight_amount = amount
    row.weight_rule = rule
    if updates.get("amount_normalisation_cap") is not None:
        row.amount_normalisation_cap = svc._dec(updates["amount_normalisation_cap"])
    if updates.get("health_formula_version"):
        row.health_formula_version = updates["health_formula_version"]

    bands_changed = payload.severity_bands is not None
    if bands_changed:
        _validate_bands(payload.severity_bands or [])
        existing = {
            svc._enum_value(b.name): b
            for b in (await db.execute(select(SeverityBand))).scalars().all()
        }
        for band in payload.severity_bands or []:
            key = svc._enum_value(band.name)
            target = existing.get(key)
            if target is None:
                target = SeverityBand(name=Severity(key))
                db.add(target)
            target.min_score = band.min_score
            target.max_score = band.max_score
            target.health_deduction = band.health_deduction
            target.colour_token = band.colour_token
            target.sort_order = band.sort_order

    await db.flush()
    after = (await _current(db)).model_dump()

    await svc.record_audit(
        db,
        actor=admin,
        action=AuditAction.SCORING_SETTINGS_UPDATED,
        entity_type="scoring_settings",
        entity_id=row.id,
        before=before,
        after=after,
        ip_address=client_ip(request),
    )
    if bands_changed:
        await svc.record_audit(
            db,
            actor=admin,
            action=AuditAction.SEVERITY_BANDS_UPDATED,
            entity_type="severity_bands",
            entity_id=row.id,
            before={"severity_bands": before.get("severity_bands")},
            after={"severity_bands": after.get("severity_bands")},
            ip_address=client_ip(request),
        )
    await db.commit()
    return await _current(db)
