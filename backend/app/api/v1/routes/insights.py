"""``/insights`` — filtered list, explainability detail, advisor actions."""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.core.constants import InsightStatus, InsightType, Severity
from app.core.dependencies import DbSession, client_ip, get_current_user, require_any_role
from app.core.exceptions import PermissionDeniedError
from app.repositories import analysis_repo, insight_repo, investor_repo
from app.schemas.common import Page, PageParams
from app.schemas.insight import (
    InsightActionRequest,
    InsightActionResponse,
    InsightDetailOut,
    InsightOut,
)
from app.services import insight_service

router = APIRouter()


@router.get(
    "",
    response_model=Page[InsightOut],
    summary="Filter insights by investor, severity, type, status or run",
)
async def list_insights(
    db: DbSession,
    pagination: PageParams,
    investor_id: Annotated[UUID | None, Query()] = None,
    run_id: Annotated[UUID | None, Query(alias="analysis_run_id")] = None,
    severity: Annotated[list[Severity] | None, Query()] = None,
    insight_type: Annotated[InsightType | None, Query()] = None,
    status: Annotated[list[InsightStatus] | None, Query()] = None,
    rule_code: Annotated[str | None, Query()] = None,
    user=Depends(require_any_role),
) -> Page[InsightOut]:
    if investor_id is not None:
        # Reuse the ownership rule so a foreign investor id 404s rather than
        # quietly returning an empty page.
        await investor_repo.get_scoped(db, investor_id, user)

    rows, total = await insight_repo.search(
        db,
        user,
        investor_id=investor_id,
        analysis_run_id=run_id,
        severity=[s.value for s in severity] if severity else None,
        insight_type=insight_type.value if insight_type else None,
        status=[s.value for s in status] if status else None,
        rule_code=rule_code,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return Page.build(
        [insight_service.present(row) for row in rows],
        total,
        pagination.page,
        pagination.page_size,
    )


@router.get(
    "/{insight_id}",
    response_model=InsightDetailOut,
    summary="Full explainability payload (README 7.4)",
)
async def get_insight(
    insight_id: UUID, db: DbSession, user=Depends(require_any_role)
) -> InsightDetailOut:
    insight = await insight_repo.get_scoped(db, insight_id, user)
    run = await analysis_repo.get(db, insight.analysis_run_id)
    return insight_service.present_detail(insight, run=run)


@router.post(
    "/{insight_id}/actions",
    response_model=InsightActionResponse,
    summary="Acknowledge / snooze / dismiss / mark discussed / reopen",
)
async def act_on_insight(
    insight_id: UUID,
    payload: InsightActionRequest,
    request: Request,
    db: DbSession,
    user=Depends(get_current_user),
) -> InsightActionResponse:
    """Advisor-only: README section 4 marks admins read-only on this loop."""
    insight = await insight_repo.get_scoped(db, insight_id, user)
    if investor_repo.is_admin(user):
        raise PermissionDeniedError(
            "Admins have read-only access to advisor workflow actions",
            details={"insight_id": str(insight_id)},
        )

    insight, action = await insight_service.apply_action(
        db,
        insight=insight,
        user=user,
        action_type=payload.action_type,
        note=payload.note,
        snooze_until=payload.snooze_until,
        ip=client_ip(request),
    )
    refreshed = await insight_repo.get_scoped(db, insight_id, user)
    from app.schemas.insight import InsightActionOut

    return InsightActionResponse(
        insight=insight_service.present(refreshed),
        action=InsightActionOut(
            id=action.id,
            insight_id=action.insight_id,
            advisor_id=action.advisor_id,
            action_type=payload.action_type,
            note=action.note,
            snooze_until=action.snooze_until,
            created_at=action.created_at,
            advisor_name=user.full_name,
        ),
    )
