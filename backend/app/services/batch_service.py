"""
Book-wide fan-out - re-analyse every client in one go.

SYNCHRONOUS ON PURPOSE. No Celery, no Redis, no worker process. A demo book is
tens of investors and each analysis is milliseconds of pure computation plus a
handful of queries; queue infrastructure would add moving parts that can fail on
stage in exchange for latency nobody would notice.

This is what makes the demo's closing scene one click: the admin lowers the
equity return assumption, hits re-run, and the whole book reprojects against the
new assumption set - because the fingerprint changed, every client gets a NEW,
diffable run rather than a silent reinterpretation of the old one.
"""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.batch import BatchRun
from app.models.investor import Investor
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.models.user import User
from app.schemas.triage import BatchRunResponse
from app.services.analysis_service import AnalysisService


SCOPE_MY_BOOK = "my_book"
SCOPE_FIRM = "firm"


class BatchService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def run_book_analysis(
        self,
        current_user: User,
        scope: str = SCOPE_MY_BOOK,
    ) -> BatchRunResponse:
        """
        Analyse every portfolio in scope, one after another.

        A failure on one client is RECORDED and the fan-out continues. Losing an
        entire book run because one portfolio has an unmappable holding would be
        a far worse outcome than an incomplete run that says which client failed
        and why.
        """
        if scope == SCOPE_FIRM and current_user.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Firm-wide analysis is restricted to admin users.",
            )

        portfolios = await self._portfolios_in_scope(current_user, scope)

        started_at = datetime.now(timezone.utc)
        batch_run = BatchRun(
            id=uuid.uuid4(),
            initiated_by=current_user.id,
            scope=scope,
            scope_ref_key=None,
            investor_count=len(portfolios),
            completed_count=0,
            failed_count=0,
            status="running",
            started_at=started_at,
            summary_json={},
        )
        self.session.add(batch_run)
        await self.session.commit()

        analysis_service = AnalysisService(self.session)
        completed = 0
        failures: List[Dict[str, Any]] = []
        run_ids: List[str] = []

        for portfolio in portfolios:
            try:
                run_id = await analysis_service.run_analysis(
                    portfolio_id=str(portfolio.id),
                    advisor_id=str(current_user.id),
                    trigger_type="batch",
                )
                run_ids.append(str(run_id))
                completed += 1
            except Exception as exc:  # noqa: BLE001 - recorded, not swallowed
                await self.session.rollback()
                failures.append(
                    {
                        "portfolio_id": str(portfolio.id),
                        "investor_id": str(portfolio.investor_id),
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )

        completed_at = datetime.now(timezone.utc)

        # Re-fetch: the per-portfolio commits inside run_analysis detach this row.
        batch_run = await self.session.get(BatchRun, batch_run.id)
        batch_run.completed_count = completed
        batch_run.failed_count = len(failures)
        batch_run.status = "success" if not failures else "partial"
        batch_run.completed_at = completed_at
        batch_run.summary_json = {
            "run_ids": run_ids,
            "failures": failures,
            "duration_ms": int((completed_at - started_at).total_seconds() * 1000),
        }
        await self.session.commit()

        return BatchRunResponse.model_validate(batch_run)

    async def get_batch_run(
        self, batch_run_id: uuid.UUID, current_user: User
    ) -> BatchRunResponse:
        batch_run = await self.session.get(BatchRun, batch_run_id)
        if batch_run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Batch run not found.",
            )
        if current_user.role != "admin" and batch_run.initiated_by != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: this batch run belongs to another advisor.",
            )
        return BatchRunResponse.model_validate(batch_run)

    # -----------------------------------------------------------------------

    async def _portfolios_in_scope(
        self, current_user: User, scope: str
    ) -> List[Portfolio]:
        """
        Portfolios with a current snapshot, scoped to the caller.

        A portfolio with no latest snapshot has nothing to analyse, so it is
        skipped rather than counted as a failure.
        """
        stmt = (
            select(Portfolio)
            .join(Investor, Investor.id == Portfolio.investor_id)
            .join(PortfolioSnapshot, PortfolioSnapshot.portfolio_id == Portfolio.id)
            .where(
                Investor.is_active.is_(True),
                PortfolioSnapshot.is_latest.is_(True),
            )
        )
        if scope != SCOPE_FIRM:
            stmt = stmt.where(Investor.advisor_id == current_user.id)

        result = await self.session.execute(stmt.order_by(Investor.client_code))
        return list(result.scalars().unique().all())
