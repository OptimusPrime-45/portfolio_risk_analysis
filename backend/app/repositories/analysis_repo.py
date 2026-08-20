import uuid
from typing import Optional, Tuple
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.analysis import AnalysisRun, PortfolioMetric
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.models.investor import Investor
from app.models.insight import Insight
from app.models.user import User


class AnalysisRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_run_by_id(self, run_id: uuid.UUID) -> Optional[AnalysisRun]:
        """
        Fetch AnalysisRun by ID with its associated portfolio, investor,
        snapshot, and snapshot metrics.
        """
        stmt = (
            select(AnalysisRun)
            .options(
                selectinload(AnalysisRun.portfolio).selectinload(Portfolio.investor),
                selectinload(AnalysisRun.snapshot).selectinload(PortfolioSnapshot.metrics),
            )
            .where(AnalysisRun.id == run_id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_run_with_insights(self, run_id: uuid.UUID) -> Optional[AnalysisRun]:
        """
        Fetch AnalysisRun by ID with all its generated insights,
        portfolio, and investor for comparison.
        """
        stmt = (
            select(AnalysisRun)
            .options(
                selectinload(AnalysisRun.portfolio).selectinload(Portfolio.investor),
                selectinload(AnalysisRun.insights),
            )
            .where(AnalysisRun.id == run_id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    def user_has_access(run: AnalysisRun, user: User) -> bool:
        """
        Check if user has access to view this analysis run.
        Admins have firm-wide access; advisors only have access to their assigned investors.
        """
        if user.role == "admin":
            return True
        if run.portfolio and run.portfolio.investor:
            return run.portfolio.investor.advisor_id == user.id
        return False
