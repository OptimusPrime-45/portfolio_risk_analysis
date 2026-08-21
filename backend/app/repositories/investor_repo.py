import uuid
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.analysis import AnalysisRun
from app.models.investor import Investor
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.models.user import User


class InvestorRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def list_investors(
        self,
        current_user: User,
        search: Optional[str] = None,
        advisor_id: Optional[uuid.UUID] = None,
        segment: Optional[str] = None,
        risk_category: Optional[str] = None,
        kyc_status: Optional[str] = None,
        limit: int = 50,
        skip: int = 0,
    ) -> List[Tuple[Investor, Optional[Portfolio], Optional[PortfolioSnapshot], Optional[AnalysisRun], Optional[User]]]:
        """
        List investors with primary portfolio, latest snapshot, latest analysis run,
        and assigned advisor. Scoped by user role (advisor sees only their book; admin sees all).
        """
        stmt = (
            select(Investor)
            .where(Investor.is_active.is_(True))
            .options(
                selectinload(Investor.advisor),
                selectinload(Investor.portfolios).selectinload(Portfolio.snapshots).selectinload(PortfolioSnapshot.analysis_runs),
            )
        )

        filters = []

        # Role-based scoping
        if current_user.role == "advisor":
            filters.append(Investor.advisor_id == current_user.id)
        elif current_user.role == "admin" and advisor_id:
            filters.append(Investor.advisor_id == advisor_id)

        # Multi-field search
        if search and search.strip():
            term = f"%{search.strip()}%"
            filters.append(
                or_(
                    Investor.full_name.ilike(term),
                    Investor.client_code.ilike(term),
                    Investor.email.ilike(term),
                )
            )

        # Domain filters
        if segment:
            segment_val = segment.value if hasattr(segment, "value") else segment
            filters.append(Investor.segment == segment_val)

        if risk_category:
            risk_val = risk_category.value if hasattr(risk_category, "value") else risk_category
            filters.append(Investor.risk_category == risk_val)

        if kyc_status:
            kyc_val = kyc_status.value if hasattr(kyc_status, "value") else kyc_status
            filters.append(Investor.kyc_status == kyc_val)

        if filters:
            stmt = stmt.where(and_(*filters))

        stmt = stmt.order_by(Investor.full_name.asc()).offset(skip).limit(limit)

        result = await self.session.execute(stmt)
        investors = result.scalars().all()

        items = []
        for inv in investors:
            # Find primary portfolio
            primary_port = next((p for p in inv.portfolios if p.is_primary), None)
            if not primary_port and inv.portfolios:
                primary_port = inv.portfolios[0]

            latest_snap = None
            latest_run = None
            if primary_port and primary_port.snapshots:
                latest_snap = next((s for s in primary_port.snapshots if s.is_latest), None)
                if not latest_snap and primary_port.snapshots:
                    latest_snap = sorted(primary_port.snapshots, key=lambda s: (s.as_of_date, s.created_at), reverse=True)[0]
                if latest_snap and latest_snap.analysis_runs:
                    latest_run = sorted(latest_snap.analysis_runs, key=lambda r: r.created_at, reverse=True)[0]

            items.append((inv, primary_port, latest_snap, latest_run, inv.advisor))

        return items

    async def get_by_id(self, investor_id: uuid.UUID) -> Optional[Investor]:
        """
        Fetch investor by ID with primary portfolio, latest snapshot, and analysis runs.
        """
        stmt = (
            select(Investor)
            .where(Investor.id == investor_id, Investor.is_active.is_(True))
            .options(
                selectinload(Investor.advisor),
                selectinload(Investor.portfolios).selectinload(Portfolio.snapshots).selectinload(PortfolioSnapshot.analysis_runs),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_client_code(self, client_code: str) -> Optional[Investor]:
        """
        Fetch investor by client_code.
        """
        stmt = select(Investor).where(Investor.client_code == client_code)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
