from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class BatchScopeEnum(str, Enum):
    my_book = "my_book"
    firm = "firm"
    segment = "segment"


class BatchRunCreate(BaseModel):
    scope: BatchScopeEnum
    scope_ref_key: str | None = None


class BatchRunResponse(BaseModel):
    id: UUID
    initiated_by: UUID
    scope: BatchScopeEnum
    scope_ref_key: str | None = None
    investor_count: int
    completed_count: int
    failed_count: int
    status: str
    summary_json: dict[str, Any] | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
