"""Ingestion job + validation report (README 6.1 STEP 1)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import Field

from app.core.constants import FileType, IngestionStatus
from app.schemas.common import APIModel, ORMModel


class RowErrorOut(APIModel):
    """One rejected row: never silently dropped."""

    row_number: int
    column: str | None = None
    value: Any = None
    reason: str
    code: str = "row_invalid"
    name: str | None = None


class RowWarningOut(APIModel):
    row_number: int | None = None
    column: str | None = None
    value: Any = None
    reason: str
    code: str = "row_warning"
    name: str | None = None


class AggregatedRowOut(APIModel):
    key: str
    name: str | None = None
    rows_merged: int
    row_numbers: list[int] = Field(default_factory=list)
    total_units: Decimal


class IngestionJobOut(ORMModel):
    id: UUID
    uploaded_by: UUID
    investor_id: UUID | None = None
    file_name: str
    file_type: FileType
    storage_path: str
    total_rows: int = 0
    valid_rows: int = 0
    error_rows: int = 0
    status: IngestionStatus
    created_at: datetime | None = None


class IngestionReportOut(IngestionJobOut):
    """The validation report the upload screen renders."""

    portfolio_id: UUID | None = None
    snapshot_id: UUID | None = None
    errors: list[RowErrorOut] = Field(default_factory=list)
    warnings: list[RowWarningOut] = Field(default_factory=list)
    aggregated: list[AggregatedRowOut] = Field(default_factory=list)
    duplicate_rows_aggregated: int = 0
    provisional_instruments: list[dict[str, Any]] = Field(default_factory=list)
    missing_columns: list[str] = Field(default_factory=list)
    totals: dict[str, Any] = Field(default_factory=dict)
    analysis_run_id: UUID | None = None


class UploadAccepted(APIModel):
    job_id: UUID
    status: IngestionStatus
    portfolio_id: UUID | None = None
    snapshot_id: UUID | None = None
    total_rows: int = 0
    valid_rows: int = 0
    error_rows: int = 0
    duplicate_rows_aggregated: int = 0
    message: str = ""
