"""``/batch`` — book / firm-wide analysis and its roll-up."""
from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status

from app.core.dependencies import DbSession, client_ip, require_any_role
from app.schemas.batch import (
    BatchAnalyseRequest,
    BatchClientRow,
    BatchRunDetail,
    BatchSummaryOut,
    BatchTopRule,
)
from app.services import batch_service
from app.workers.tasks import run_batch

router = APIRouter()


@router.post(
    "/analyse",
    response_model=BatchRunDetail,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger a book or firm-wide analysis",
)
async def batch_analyse(
    payload: BatchAnalyseRequest,
    request: Request,
    db: DbSession,
    background: BackgroundTasks,
    user=Depends(require_any_role),
) -> BatchRunDetail:
    batch = await batch_service.create_batch(
        db,
        user,
        scope=payload.scope,
        scope_ref_key=payload.scope_ref_key,
        ip=client_ip(request),
    )
    background.add_task(run_batch, batch.id, user.id)
    detail = BatchRunDetail.model_validate(batch)
    detail.summary_json = batch.summary_json or {}
    detail.summary.headline = (
        f"{batch.investor_count} client(s) queued for analysis"
    )
    return detail


@router.get(
    "/{batch_id}",
    response_model=BatchRunDetail,
    summary="Roll-up summary for one batch run",
)
async def get_batch(
    batch_id: UUID, db: DbSession, user=Depends(require_any_role)
) -> BatchRunDetail:
    batch = await batch_service.get_scoped(db, batch_id, user)
    detail = BatchRunDetail.model_validate(batch)
    stored = dict(batch.summary_json or {})
    detail.summary_json = stored

    # While the batch is still running, aggregate live so the poll shows progress.
    payload = stored if "insights_count" in stored else await batch_service.build_rollup(
        db, batch.id
    )
    detail.summary = BatchSummaryOut(
        total_amount_at_risk=Decimal(str(payload.get("total_amount_at_risk", 0) or 0)),
        total_opportunity_amount=Decimal(
            str(payload.get("total_opportunity_amount", 0) or 0)
        ),
        total_idle_cash=Decimal(str(payload.get("total_idle_cash", 0) or 0)),
        clients_with_idle_cash=int(payload.get("clients_with_idle_cash", 0) or 0),
        clients_breaching_allocation=int(
            payload.get("clients_breaching_allocation", 0) or 0
        ),
        clients_analysed=int(payload.get("clients_analysed", 0) or 0),
        clients_failed=int(payload.get("clients_failed", 0) or 0),
        insights_count=int(payload.get("insights_count", 0) or 0),
        severity_mix=payload.get("severity_mix", {}) or {},
        average_health_score=(
            Decimal(str(payload["average_health_score"]))
            if payload.get("average_health_score") not in (None, "")
            else None
        ),
        top_rules=[
            BatchTopRule(
                rule_code=str(r.get("rule_code", "")),
                insights_count=int(r.get("insights_count", 0)),
                investors_count=int(r.get("investors_count", 0)),
                total_affected_amount=Decimal(str(r.get("total_affected_amount", 0) or 0)),
            )
            for r in payload.get("top_rules", []) or []
        ],
        headline=str(payload.get("headline", "") or ""),
    )
    detail.clients = [
        BatchClientRow(**row) for row in await batch_service.client_rows(db, batch.id)
    ]
    return detail
