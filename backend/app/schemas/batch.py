"""Batch (book / firm-wide) analysis schemas — README 6.3."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import Field

from app.core.constants import BatchScope, BatchStatus
from app.schemas.common import APIModel, ORMModel


class BatchAnalyseRequest(APIModel):
    scope: BatchScope = BatchScope.MY_BOOK
    #: Segment name when ``scope = segment``; advisor id (as str) is also accepted
    #: by an admin running one advisor's book.
    scope_ref_key: str | None = None


class BatchRunOut(ORMModel):
    id: UUID
    initiated_by: UUID
    scope: BatchScope
    scope_ref_key: str | None = None
    investor_count: int = 0
    completed_count: int = 0
    failed_count: int = 0
    status: BatchStatus
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime | None = None


class BatchTopRule(APIModel):
    rule_code: str
    insights_count: int
    investors_count: int
    total_affected_amount: Decimal


class BatchClientRow(APIModel):
    investor_id: UUID
    investor_name: str
    client_code: str
    run_id: UUID | None = None
    status: str
    health_score: Decimal | None = None
    insights_count: int = 0
    total_amount_at_risk: Decimal = Decimal("0")
    total_opportunity_amount: Decimal = Decimal("0")
    error_message: str | None = None


class BatchSummaryOut(APIModel):
    total_amount_at_risk: Decimal = Decimal("0")
    total_opportunity_amount: Decimal = Decimal("0")
    total_idle_cash: Decimal = Decimal("0")
    clients_with_idle_cash: int = 0
    clients_breaching_allocation: int = 0
    clients_analysed: int = 0
    clients_failed: int = 0
    insights_count: int = 0
    severity_mix: dict[str, int] = Field(default_factory=dict)
    average_health_score: Decimal | None = None
    top_rules: list[BatchTopRule] = Field(default_factory=list)
    headline: str = ""


class BatchRunDetail(BatchRunOut):
    summary: BatchSummaryOut = Field(default_factory=BatchSummaryOut)
    clients: list[BatchClientRow] = Field(default_factory=list)
    summary_json: dict[str, Any] = Field(default_factory=dict)
