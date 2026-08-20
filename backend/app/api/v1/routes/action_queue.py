"""``/action-queue`` — the cross-client prioritised queue (README 6.1 STEP 9).

    ORDER BY severity_rank DESC, priority_score DESC, affected_amount DESC
    WHERE status = 'open'

grouped by investor so the dashboard can lead with
*"Call Ramesh first: 2 high-severity, ₹6.6L affected"*. Both shapes come back in
one payload: the grouped roll-up for the call list, and the flat ordered list for
the queue itself.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.constants import Severity
from app.core.dependencies import DbSession, require_any_role
from app.repositories import insight_repo, investor_repo
from app.schemas.insight import ActionQueueGroup, ActionQueueOut
from app.services import insight_service
from app.utils.money import format_compact_rupees

router = APIRouter()

SEVERITY_LABELS = {
    Severity.CRITICAL: "critical",
    Severity.HIGH: "high-severity",
    Severity.MEDIUM: "medium",
    Severity.LOW: "low",
}


@router.get(
    "",
    response_model=ActionQueueOut,
    summary="Cross-client prioritised action queue",
)
async def action_queue(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    investor_id: Annotated[UUID | None, Query()] = None,
    severity: Annotated[list[Severity] | None, Query()] = None,
    user=Depends(require_any_role),
) -> ActionQueueOut:
    if investor_id is not None:
        await investor_repo.get_scoped(db, investor_id, user)

    # A snooze that has expired belongs back in the queue, so settle those first.
    await insight_service.reopen_expired_snoozes(
        db, await investor_repo.ids_for_user(db, user)
    )

    rows = await insight_repo.action_queue(
        db,
        user,
        limit=limit,
        investor_id=investor_id,
        severity=[s.value for s in severity] if severity else None,
    )

    items = [insight_service.present(row) for row in rows]
    groups: dict[UUID, ActionQueueGroup] = {}
    severity_mix: dict[str, int] = {}
    total_amount = Decimal("0")

    for row, card in zip(rows, items):
        investor = row.investor
        group = groups.get(row.investor_id)
        if group is None:
            group = ActionQueueGroup(
                investor_id=row.investor_id,
                investor_name=investor.full_name if investor else "",
                client_code=investor.client_code if investor else "",
                risk_category=str(investor.risk_category) if investor else None,
                segment=str(investor.segment) if investor else None,
            )
            groups[row.investor_id] = group

        key = card.severity if isinstance(card.severity, str) else card.severity.value
        severity_mix[key] = severity_mix.get(key, 0) + 1
        setattr(group, f"{key}_count", getattr(group, f"{key}_count", 0) + 1)
        group.open_insights_count += 1
        amount = Decimal(str(card.affected_amount or 0))
        group.total_affected_amount += amount
        total_amount += amount
        group.insight_ids.append(card.id)
        if group.top_severity is None or card.severity_rank > insight_repo.severity_rank(
            group.top_severity
        ):
            group.top_severity = card.severity
        group.top_priority_score = max(
            group.top_priority_score, Decimal(str(card.priority_score))
        )

    ordered = sorted(
        groups.values(),
        key=lambda g: (
            -insight_repo.severity_rank(g.top_severity or "low"),
            -g.top_priority_score,
            -g.total_affected_amount,
            g.investor_name,
        ),
    )
    for group in ordered:
        group.headline = _headline(group)

    return ActionQueueOut(
        generated_at=datetime.now(timezone.utc),
        total_open_insights=len(items),
        total_investors=len(ordered),
        total_affected_amount=total_amount,
        severity_mix=severity_mix,
        groups=ordered,
        items=items,
    )


def _headline(group: ActionQueueGroup) -> str:
    """"Call Ramesh first: 2 high-severity, ₹6.6L affected"."""
    first_name = (group.investor_name or "").split(" ")[0] or group.client_code
    counts = []
    for severity in (Severity.CRITICAL, Severity.HIGH, Severity.MEDIUM, Severity.LOW):
        count = getattr(group, f"{severity.value}_count", 0)
        if count:
            counts.append(f"{count} {SEVERITY_LABELS[severity]}")
    detail = ", ".join(counts) or "no open insights"
    return (
        f"Call {first_name} first: {detail}, "
        f"{format_compact_rupees(group.total_affected_amount)} affected"
    )
