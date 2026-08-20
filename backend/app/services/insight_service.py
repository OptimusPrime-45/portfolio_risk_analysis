"""Insight persistence, state carry-forward and the advisor action loop.

README section 5 rule 4 / architecture section 6 -- the graded behaviour:

* ``insight_fingerprint`` (``rule_code:dimension:dimension_value``) is the stable
  identity of a finding across runs.
* On a re-run, a new insight whose fingerprint matches one the advisor had
  **acknowledged / snoozed / dismissed** inherits that status instead of
  reappearing as ``open``. Without this, one threshold tweak re-noises the whole
  action queue.
* The prior insight it replaced becomes ``superseded``.
* A prior insight whose fingerprint no longer fires becomes ``resolved``.
* A snooze that has expired reopens instead of carrying forward.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Iterable, Sequence
from uuid import UUID

from sqlalchemy import select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    CARRY_FORWARD_STATUSES,
    ActionType,
    AuditAction,
    Dimension,
    InsightStatus,
    InsightType,
    ObservedUnit,
    Operator,
    RunStatus,
    Severity,
)
from app.core.exceptions import ValidationError
from app.core.logging import get_logger
from app.engine.contracts import EngineResult, ScoredFinding
from app.models.analysis import AnalysisRun
from app.models.config import RuleDefinition
from app.models.insight import Insight, InsightHolding
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio
from app.repositories import insight_repo
from app.services import audit_service

logger = get_logger(__name__)

__all__ = [
    "persist_run_insights",
    "apply_action",
    "reopen_expired_snoozes",
    "carry_forward_status",
]

ACTION_TO_STATUS = {
    ActionType.ACKNOWLEDGE: InsightStatus.ACKNOWLEDGED,
    ActionType.SNOOZE: InsightStatus.SNOOZED,
    ActionType.DISMISS: InsightStatus.DISMISSED,
    # "Discussed with the client" is a stronger form of acknowledgement, not a
    # separate lifecycle state -- the schema has no `discussed` status and the
    # action row itself is the record of the conversation.
    ActionType.MARK_DISCUSSED: InsightStatus.ACKNOWLEDGED,
    ActionType.REOPEN: InsightStatus.OPEN,
}

ACTION_TO_AUDIT = {
    ActionType.ACKNOWLEDGE: AuditAction.INSIGHT_ACKNOWLEDGED,
    ActionType.SNOOZE: AuditAction.INSIGHT_SNOOZED,
    ActionType.DISMISS: AuditAction.INSIGHT_DISMISSED,
    ActionType.MARK_DISCUSSED: AuditAction.INSIGHT_MARKED_DISCUSSED,
    ActionType.REOPEN: AuditAction.INSIGHT_REOPENED,
}


def _enum(value: Any, enum_cls, default):
    if isinstance(value, enum_cls):
        return value
    try:
        return enum_cls(str(value))
    except (ValueError, TypeError):
        return default


def _status_of(insight: Insight) -> InsightStatus:
    return _enum(insight.status, InsightStatus, InsightStatus.OPEN)


def carry_forward_status(
    prior: Insight | None, *, now: datetime | None = None
) -> tuple[InsightStatus, datetime | None, str]:
    """What status a re-fired finding should take, and why.

    Returns ``(status, snoozed_until, reason)``.
    """
    now = now or datetime.now(timezone.utc)
    if prior is None:
        return InsightStatus.OPEN, None, "new"

    status = _status_of(prior)
    if status not in CARRY_FORWARD_STATUSES:
        return InsightStatus.OPEN, None, "prior_not_actioned"

    if status is InsightStatus.SNOOZED:
        until = prior.snoozed_until
        if until is not None:
            if until.tzinfo is None:
                until = until.replace(tzinfo=timezone.utc)
            if until <= now:
                # The snooze ran out; the advisor asked to see this again.
                return InsightStatus.OPEN, None, "snooze_expired"
        return InsightStatus.SNOOZED, prior.snoozed_until, "carried_forward"

    return status, None, "carried_forward"


async def _previous_insights(
    db: AsyncSession, *, investor_id: UUID, portfolio_id: UUID, current_run_id: UUID
) -> list[Insight]:
    """Every still-live insight for this portfolio from a run other than this one."""
    stmt = (
        select(Insight)
        .join(AnalysisRun, AnalysisRun.id == Insight.analysis_run_id)
        .where(
            Insight.investor_id == investor_id,
            AnalysisRun.portfolio_id == portfolio_id,
            Insight.analysis_run_id != current_run_id,
            Insight.status.notin_(
                [InsightStatus.SUPERSEDED, InsightStatus.RESOLVED]
            ),
        )
        .order_by(Insight.created_at.desc())
    )
    return list((await db.execute(stmt)).scalars().unique().all())


async def _rule_definition_ids(db: AsyncSession) -> dict[str, RuleDefinition]:
    rows = (await db.execute(select(RuleDefinition))).scalars().all()
    return {row.code: row for row in rows}


def _uuid_or_none(value: Any) -> UUID | None:
    if value is None:
        return None
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return None


async def persist_run_insights(
    db: AsyncSession,
    *,
    run: AnalysisRun,
    investor: Investor,
    result: EngineResult,
    now: datetime | None = None,
) -> list[Insight]:
    """Insert this run's insights, carrying advisor state forward (STEP 8)."""
    now = now or datetime.now(timezone.utc)
    definitions = await _rule_definition_ids(db)
    previous = await _previous_insights(
        db,
        investor_id=investor.id,
        portfolio_id=run.portfolio_id,
        current_run_id=run.id,
    )
    prior_by_fingerprint: dict[str, Insight] = {}
    for insight in previous:  # ordered newest first, so the first wins
        prior_by_fingerprint.setdefault(insight.insight_fingerprint, insight)

    valid_holding_ids = {
        row for row in (
            await db.execute(
                select(Holding.id).where(Holding.snapshot_id == run.snapshot_id)
            )
        ).scalars().all()
    }

    created: list[Insight] = []
    created_pairs: list[tuple[Insight, ScoredFinding]] = []
    seen: set[str] = set()

    for scored in result.scored:
        finding = scored.finding
        definition = definitions.get(finding.rule_code)
        if definition is None:
            # A rule fired that has no catalogue row: skip rather than violate
            # the NOT NULL FK, and say so loudly in the run log.
            logger.error(
                "Rule %s fired but has no rule_definitions row; insight dropped",
                finding.rule_code,
            )
            result.rule_errors.setdefault(
                finding.rule_code, "no rule_definitions row for this code"
            )
            continue

        fingerprint = scored.fingerprint
        seen.add(fingerprint)
        prior = prior_by_fingerprint.get(fingerprint)
        status, snoozed_until, reason = carry_forward_status(prior, now=now)

        insight = Insight(
            analysis_run_id=run.id,
            investor_id=investor.id,
            rule_definition_id=definition.id,
            rule_config_id=_uuid_or_none(scored.rule_config_id),
            insight_fingerprint=fingerprint[:255],
            insight_type=_enum(finding.insight_type, InsightType, InsightType.RISK),
            title=(finding.title or definition.name)[:255],
            dimension=_enum(finding.dimension, Dimension, Dimension.PORTFOLIO),
            dimension_value=str(finding.dimension_value)[:200],
            observed_value=Decimal(str(finding.observed_value)),
            observed_unit=_enum(finding.observed_unit, ObservedUnit, ObservedUnit.PCT),
            observed_amount=Decimal(str(finding.observed_amount or 0)),
            threshold_value=Decimal(str(finding.threshold_value)),
            threshold_operator=_enum(finding.threshold_operator, Operator, Operator.GT),
            threshold_source_scope=str(finding.threshold_source_scope)[:100],
            breach_magnitude=Decimal(str(finding.breach_magnitude or 0)),
            affected_amount=Decimal(str(finding.affected_amount or 0)),
            priority_score=Decimal(str(scored.priority_score)),
            severity=_enum(scored.severity, Severity, Severity.LOW),
            explanation_text=scored.explanation_text,
            suggested_action=scored.suggested_action,
            evidence_json=audit_service.jsonable(
                {
                    **(scored.evidence_json or {}),
                    "carry_forward": {
                        "reason": reason,
                        "inherited_from_insight_id": str(prior.id) if prior else None,
                        "inherited_status": status.value,
                    },
                }
            ),
            status=status,
            snoozed_until=snoozed_until,
        )
        db.add(insight)
        created.append(insight)
        created_pairs.append((insight, scored))

    await db.flush()

    # -- evidence links ----------------------------------------------------
    for insight, scored in created_pairs:
        for contributor in scored.finding.contributing_holdings:
            holding_id = _uuid_or_none(contributor.holding_id)
            if holding_id is None or holding_id not in valid_holding_ids:
                continue
            db.add(
                InsightHolding(
                    insight_id=insight.id,
                    holding_id=holding_id,
                    contribution_amount=Decimal(str(contributor.value)),
                    contribution_weight_pct=Decimal(str(contributor.weight_pct)),
                )
            )

    # -- retire the prior run's rows --------------------------------------
    superseded, resolved = [], []
    for insight in previous:
        if insight.insight_fingerprint in seen:
            insight.status = InsightStatus.SUPERSEDED
            superseded.append(insight.id)
        else:
            # The condition stopped firing: this is a genuine resolution.
            insight.status = InsightStatus.RESOLVED
            resolved.append(insight.id)

    await db.flush()
    logger.info(
        "Run %s: %d insights persisted, %d superseded, %d resolved",
        run.id,
        len(created),
        len(superseded),
        len(resolved),
    )
    return created


# ---------------------------------------------------------------------------
# Advisor action loop (README 6.1 STEP 10)
# ---------------------------------------------------------------------------
async def apply_action(
    db: AsyncSession,
    *,
    insight: Insight,
    user: Any,
    action_type: ActionType,
    note: str | None = None,
    snooze_until: datetime | None = None,
    ip: str | None = None,
):
    """Record the action, move the status, write the audit row. All three, always."""
    action_type = _enum(action_type, ActionType, None)
    if action_type is None:
        raise ValidationError("Unknown action type")

    if action_type is ActionType.SNOOZE:
        if snooze_until is None:
            raise ValidationError("snooze_until is required when snoozing an insight")
        if snooze_until.tzinfo is None:
            snooze_until = snooze_until.replace(tzinfo=timezone.utc)
        if snooze_until <= datetime.now(timezone.utc):
            raise ValidationError("snooze_until must be in the future")
    else:
        snooze_until = None

    before = {
        "status": _status_of(insight).value,
        "snoozed_until": insight.snoozed_until,
    }

    action = await insight_repo.add_action(
        db,
        insight_id=insight.id,
        advisor_id=user.id,
        action_type=action_type,
        note=note,
        snooze_until=snooze_until,
    )

    insight.status = ACTION_TO_STATUS[action_type]
    insight.snoozed_until = snooze_until
    await db.flush()

    await audit_service.log(
        db,
        actor_user_id=user.id,
        action=ACTION_TO_AUDIT[action_type].value,
        entity_type="insight",
        entity_id=insight.id,
        before=before,
        after={
            "status": insight.status,
            "snoozed_until": insight.snoozed_until,
            "note": note,
            "action_type": action_type.value,
        },
        ip=ip,
    )
    await db.commit()
    return insight, action


async def reopen_expired_snoozes(
    db: AsyncSession, investor_ids: Sequence[UUID] | None = None
) -> int:
    """A snooze that has run out reopens; the advisor asked to see it again."""
    now = datetime.now(timezone.utc)
    stmt = (
        sa_update(Insight)
        .where(
            Insight.status == InsightStatus.SNOOZED,
            Insight.snoozed_until.is_not(None),
            Insight.snoozed_until <= now,
        )
        .values(status=InsightStatus.OPEN, snoozed_until=None)
    )
    if investor_ids:
        stmt = stmt.where(Insight.investor_id.in_(list(investor_ids)))
    result = await db.execute(stmt)
    count = int(result.rowcount or 0)
    if count:
        await db.commit()
    return count


# ---------------------------------------------------------------------------
# Comparison helpers (Demo scenario 5)
# ---------------------------------------------------------------------------
def index_by_fingerprint(insights: Iterable[Insight]) -> dict[str, Insight]:
    out: dict[str, Insight] = {}
    for insight in insights:
        out.setdefault(insight.insight_fingerprint, insight)
    return out


async def insights_for_runs(
    db: AsyncSession, run_ids: Sequence[UUID]
) -> dict[UUID, list[Insight]]:
    if not run_ids:
        return {}
    stmt = (
        select(Insight)
        .where(Insight.analysis_run_id.in_(list(run_ids)))
        .order_by(Insight.priority_score.desc())
    )
    out: dict[UUID, list[Insight]] = {}
    for insight in (await db.execute(stmt)).scalars().unique().all():
        out.setdefault(insight.analysis_run_id, []).append(insight)
    return out


async def open_counts_for_portfolio(db: AsyncSession, portfolio_id: UUID) -> int:
    stmt = (
        select(Insight.id)
        .join(AnalysisRun, AnalysisRun.id == Insight.analysis_run_id)
        .where(
            AnalysisRun.portfolio_id == portfolio_id,
            AnalysisRun.status == RunStatus.SUCCESS,
            Insight.status == InsightStatus.OPEN,
        )
    )
    return len(list((await db.execute(stmt)).scalars().all()))


# ---------------------------------------------------------------------------
# Presenters
# ---------------------------------------------------------------------------
def present(insight: Insight, *, rule_code: str | None = None):
    """ORM row -> the card schema, with the fields the table cannot store."""
    from app.schemas.insight import InsightOut

    investor = getattr(insight, "investor", None)
    definition = getattr(insight, "rule_definition", None)
    out = InsightOut.model_validate(insight)
    out.rule_code = rule_code or (definition.code if definition is not None else None)
    out.severity_rank = insight_repo.severity_rank(insight.severity)
    if investor is not None:
        out.investor_name = investor.full_name
        out.client_code = investor.client_code
    return out


def present_detail(insight: Insight, *, run: AnalysisRun | None = None):
    """The full README 7.4 explainability payload, ready to render."""
    from app.schemas.insight import (
        ContributingHoldingOut,
        InsightActionOut,
        InsightDetailOut,
    )

    definition = getattr(insight, "rule_definition", None)
    config = getattr(insight, "rule_config", None)
    evidence = dict(insight.evidence_json or {})
    detail = InsightDetailOut.model_validate(present(insight).model_dump())
    detail.evidence_json = evidence
    detail.rule_name = definition.name if definition is not None else None
    detail.rule_description = definition.description if definition is not None else None
    detail.config_version = config.version if config is not None else None
    detail.config_fingerprint = (
        evidence.get("config_fingerprint")
        or (run.config_fingerprint if run is not None else None)
    )
    detail.why = evidence.get("why")
    detail.contributing_holdings = [
        ContributingHoldingOut(
            holding_id=link.holding_id,
            instrument_id=(
                link.holding.instrument_id if link.holding is not None else None
            ),
            name=(
                link.holding.instrument.name
                if link.holding is not None and link.holding.instrument is not None
                else ""
            ),
            value=Decimal(str(link.contribution_amount)),
            weight_pct=Decimal(str(link.contribution_weight_pct)),
            contribution_amount=Decimal(str(link.contribution_amount)),
            contribution_weight_pct=Decimal(str(link.contribution_weight_pct)),
        )
        for link in getattr(insight, "insight_holdings", []) or []
    ]
    detail.actions = [
        InsightActionOut(
            id=action.id,
            insight_id=action.insight_id,
            advisor_id=action.advisor_id,
            action_type=_enum(action.action_type, ActionType, ActionType.ACKNOWLEDGE),
            note=action.note,
            snooze_until=action.snooze_until,
            created_at=action.created_at,
            advisor_name=(
                action.advisor.full_name if getattr(action, "advisor", None) else None
            ),
        )
        for action in sorted(
            getattr(insight, "actions", []) or [],
            key=lambda a: a.created_at or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )
    ]
    return detail


async def portfolio_of(db: AsyncSession, insight: Insight) -> Portfolio | None:
    run = await db.get(AnalysisRun, insight.analysis_run_id)
    if run is None:
        return None
    return await db.get(Portfolio, run.portfolio_id)
