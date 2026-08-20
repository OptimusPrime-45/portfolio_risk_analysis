from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ReportCreate(BaseModel):
    investor_id: UUID
    analysis_run_id: UUID
    report_type: str = "full_portfolio_review"


class ReportResponse(BaseModel):
    id: UUID
    investor_id: UUID
    analysis_run_id: UUID
    report_type: str
    file_path: str
    status: str
    generated_by: UUID
    generated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
