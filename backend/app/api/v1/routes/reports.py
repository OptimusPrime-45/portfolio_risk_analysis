"""``/reports`` — generate and download a client report.

The renderer produces a **self-contained HTML** document rather than a PDF
(WeasyPrint's native dependencies are not installable on the demo machine); the
browser's Print-to-PDF gives an identical page. See ``report_service``.
"""
from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import FileResponse

from app.core.constants import ReportStatus
from app.core.dependencies import DbSession, require_any_role
from app.core.exceptions import NotFoundError
from app.repositories import investor_repo
from app.schemas.report import ReportCreateRequest, ReportOut
from app.services import report_service

router = APIRouter()


def _present(report) -> ReportOut:
    out = ReportOut.model_validate(report)
    out.file_name = Path(report.file_path).name
    out.download_url = f"/api/v1/reports/{report.id}?download=true"
    out.content_type = "text/html"
    return out


@router.post(
    "",
    response_model=ReportOut,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a report",
)
async def create_report(
    payload: ReportCreateRequest, db: DbSession, user=Depends(require_any_role)
) -> ReportOut:
    investor = await investor_repo.get_scoped(db, payload.investor_id, user)
    report = await report_service.generate(
        db,
        investor=investor,
        user=user,
        report_type=payload.report_type,
        analysis_run_id=payload.analysis_run_id,
        include_dismissed=payload.include_dismissed,
    )
    return _present(report)


@router.get(
    "/{report_id}",
    summary="Report status, or the file itself with ?download=true",
    response_model=None,
)
async def get_report(
    report_id: UUID,
    db: DbSession,
    download: bool = Query(False),
    user=Depends(require_any_role),
):
    report = await report_service.get_scoped(db, report_id, user)
    if not download:
        return _present(report)

    if report.status is not ReportStatus.READY:
        raise NotFoundError(
            f"Report {report_id} is not ready (status: {report.status})"
        )
    path = Path(report.file_path)
    if not path.exists():
        raise NotFoundError(f"Report file for {report_id} is missing on disk")
    return FileResponse(
        path,
        media_type="text/html",
        filename=path.name,
    )
