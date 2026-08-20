import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class IngestionFileType(str, Enum):
    CSV = "csv"
    JSON = "json"
    XLSX = "xlsx"


class IngestionStatus(str, Enum):
    PENDING = "pending"
    VALIDATING = "validating"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


class IngestionJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    uploaded_by: uuid.UUID
    investor_id: Optional[uuid.UUID] = None

    file_name: str
    file_type: IngestionFileType

    total_rows: int
    valid_rows: int
    error_rows: int

    status: IngestionStatus

    error_report_json: Dict[str, Any] = Field(
        default_factory=dict
    )

    created_at: datetime
    updated_at: datetime


class IngestionUploadResponse(BaseModel):
    job_id: uuid.UUID
    snapshot_id: Optional[uuid.UUID] = None

    status: IngestionStatus

    total_rows: int
    valid_rows: int
    error_rows: int

    errors: List[Dict[str, Any]] = Field(
        default_factory=list
    )