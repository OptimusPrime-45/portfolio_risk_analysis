"""CAS upload and the validation report (README 6.1 STEP 1)."""
from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile, status

from app.core.constants import IngestionStatus, TriggerType
from app.core.dependencies import (
    DbSession,
    client_ip,
    get_current_user,
    require_investor_write_access,
)
from app.core.exceptions import NotFoundError, ValidationError
from app.repositories import investor_repo
from app.schemas.ingestion import (
    AggregatedRowOut,
    IngestionReportOut,
    RowErrorOut,
    RowWarningOut,
    UploadAccepted,
)
from app.services import ingestion_service
from app.workers.tasks import analyse_snapshot

router = APIRouter()

MAX_UPLOAD_BYTES = 8 * 1024 * 1024


@router.post(
    "/investors/{investor_id}/portfolios/upload",
    response_model=UploadAccepted,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a CAS / holdings file (CSV or JSON)",
    tags=["ingestion"],
)
async def upload_portfolio(
    request: Request,
    db: DbSession,
    background: BackgroundTasks,
    file: Annotated[UploadFile, File(description="CSV or JSON holdings file")],
    as_of_date: Annotated[date | None, Form()] = None,
    portfolio_id: Annotated[UUID | None, Form()] = None,
    analyse: Annotated[bool, Form()] = False,
    investor=Depends(require_investor_write_access),
    user=Depends(get_current_user),
) -> UploadAccepted:
    """Parse, validate, resolve instruments and write an immutable snapshot.

    Admins are deliberately excluded (``require_investor_write_access``): upload
    is an advisor workflow action, and README section 4 marks admins read-only
    on the advisor loop.
    """
    content = await file.read()
    if not content:
        raise ValidationError("Uploaded file is empty")
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValidationError(
            f"File is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB"
        )

    job, report = await ingestion_service.ingest(
        db,
        investor=investor,
        user=user,
        filename=file.filename or "upload.csv",
        content=content,
        content_type=file.content_type,
        as_of_date=as_of_date,
        portfolio_id=portfolio_id,
        ip=client_ip(request),
    )

    snapshot_id = report.get("snapshot_id")
    if analyse and snapshot_id and job.status is not IngestionStatus.FAILED:
        background.add_task(
            analyse_snapshot,
            UUID(str(snapshot_id)),
            user.id,
            TriggerType.INGESTION.value,
        )

    return UploadAccepted(
        job_id=job.id,
        status=job.status,
        portfolio_id=UUID(report["portfolio_id"]) if report.get("portfolio_id") else None,
        snapshot_id=UUID(str(snapshot_id)) if snapshot_id else None,
        total_rows=job.total_rows,
        valid_rows=job.valid_rows,
        error_rows=job.error_rows,
        duplicate_rows_aggregated=int(report.get("duplicate_rows_aggregated", 0)),
        message=_message(job, report),
    )


def _message(job, report: dict) -> str:
    if job.status is IngestionStatus.FAILED:
        first = (report.get("errors") or [{}])[0]
        return f"Ingestion failed: {first.get('reason', 'no valid rows')}"
    if job.status is IngestionStatus.PARTIAL:
        return (
            f"{job.valid_rows} row(s) ingested, {job.error_rows} rejected. "
            f"See the validation report for every rejected row."
        )
    return f"{job.valid_rows} row(s) ingested."


@router.get(
    "/ingestion/{job_id}",
    response_model=IngestionReportOut,
    summary="Validation report for one ingestion job",
    tags=["ingestion"],
)
async def get_ingestion_report(
    job_id: UUID, db: DbSession, user=Depends(get_current_user)
) -> IngestionReportOut:
    job = await ingestion_service.get_job(db, job_id)
    if job is None:
        raise NotFoundError(f"Ingestion job {job_id} not found")
    if job.investor_id is not None:
        # Ownership is inherited from the investor; a miss looks like a 404.
        await investor_repo.get_scoped(db, job.investor_id, user)
    elif not investor_repo.is_admin(user) and job.uploaded_by != user.id:
        raise NotFoundError(f"Ingestion job {job_id} not found")

    report = dict(job.error_report_json or {})
    out = IngestionReportOut.model_validate(job)
    # The report is stored as JSONB, so rebuild the typed rows rather than
    # letting raw dicts through the response model.
    out.errors = [RowErrorOut.model_validate(e) for e in report.get("errors", [])]
    out.warnings = [RowWarningOut.model_validate(w) for w in report.get("warnings", [])]
    out.aggregated = [
        AggregatedRowOut.model_validate(a) for a in report.get("aggregated", [])
    ]
    out.missing_columns = report.get("missing_columns", [])
    out.provisional_instruments = report.get("provisional_instruments", [])
    out.duplicate_rows_aggregated = int(report.get("duplicate_rows_aggregated", 0) or 0)
    out.totals = report.get("totals", {})
    out.portfolio_id = _as_uuid(report.get("portfolio_id"))
    out.snapshot_id = _as_uuid(report.get("snapshot_id"))
    if out.snapshot_id:
        run = await _latest_run_for_snapshot(db, out.snapshot_id)
        out.analysis_run_id = run.id if run else None
    return out


def _as_uuid(value) -> UUID | None:
    try:
        return UUID(str(value)) if value else None
    except (ValueError, TypeError):
        return None


async def _latest_run_for_snapshot(db, snapshot_id):
    from sqlalchemy import select

    from app.models.analysis import AnalysisRun

    stmt = (
        select(AnalysisRun)
        .where(AnalysisRun.snapshot_id == snapshot_id)
        .order_by(AnalysisRun.created_at.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()
