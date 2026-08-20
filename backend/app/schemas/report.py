"""Report generation schemas.

The MVP renders a **self-contained HTML** document rather than a PDF: WeasyPrint
needs GTK/Pango native libraries that are not installed on the demo machine, and
a browser "Print to PDF" of this file produces the same page. The
``explanation_text`` is reused verbatim from the insight rows so the document and
the screen cannot drift.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from app.core.constants import ReportStatus, ReportType
from app.schemas.common import APIModel, ORMModel


class ReportCreateRequest(APIModel):
    investor_id: UUID
    report_type: ReportType = ReportType.CLIENT_SUMMARY
    analysis_run_id: UUID | None = None
    batch_run_id: UUID | None = None
    include_dismissed: bool = False


class ReportOut(ORMModel):
    id: UUID
    investor_id: UUID
    analysis_run_id: UUID | None = None
    report_type: ReportType
    file_path: str
    status: ReportStatus
    generated_by: UUID
    generated_at: datetime | None = None
    created_at: datetime | None = None
    #: Convenience for the UI; the download endpoint streams the file.
    download_url: str | None = None
    file_name: str | None = None
    content_type: str = "text/html"
    error_message: str | None = None
