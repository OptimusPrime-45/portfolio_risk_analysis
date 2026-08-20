import uuid
from decimal import Decimal
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analysis import AnalysisRun
from app.models.investor import Investor
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.models.user import User
from app.schemas.investor import (
    InvestorCreate,
    InvestorDetailResponse,
    InvestorUpdate,
)


class InvestorService:

    @staticmethod
    async def list_investors(
        db: AsyncSession,
        current_user: User,
        search: Optional[str] = None,
        segment: Optional[str] = None,
        risk_category: Optional[str] = None,
    ) -> List[Investor]:
        """
        Return investors accessible to the current user.

        Advisors can only see investors assigned to them.
        Admins can see all active investors.
        Other roles are denied access.
        """

        # Explicit role authorization
        if current_user.role not in {"admin", "advisor"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User does not have permission to access investors",
            )

        stmt = select(Investor).where(
            Investor.is_active.is_(True)
        )

        # Advisors can only access their assigned book.
        if current_user.role == "advisor":
            stmt = stmt.where(
                Investor.advisor_id == current_user.id
            )

        # Search by investor name or client code.
        if search:
            search_term = search.strip()

            if search_term:
                stmt = stmt.where(
                    Investor.full_name.ilike(f"%{search_term}%")
                    | Investor.client_code.ilike(f"%{search_term}%")
                )

        # Optional filters.
        if segment:
            segment_val = segment.value if hasattr(segment, "value") else segment
            stmt = stmt.where(
                Investor.segment == segment_val
            )

        if risk_category:
            risk_val = risk_category.value if hasattr(risk_category, "value") else risk_category
            stmt = stmt.where(
                Investor.risk_category == risk_val
            )

        stmt = stmt.order_by(
            Investor.full_name.asc()
        )

        result = await db.execute(stmt)

        return list(result.scalars().all())

    @staticmethod
    async def create_investor(
        db: AsyncSession,
        data: InvestorCreate,
        current_user: User,
    ) -> Investor:
        """
        Create an investor and initialize their primary portfolio.

        Advisor:
            The investor is automatically assigned to the
            currently authenticated advisor.

        Admin:
            Admin must explicitly provide advisor_id.
            The selected advisor must exist, be active,
            and have the advisor role.
        """

        # ---------------------------------------------------------
        # Determine advisor assignment
        # ---------------------------------------------------------

        if current_user.role == "advisor":
            # Advisors can only create investors for themselves.
            advisor_id = current_user.id

        elif current_user.role == "admin":
            # Admin must explicitly assign an advisor.
            if data.advisor_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="advisor_id is required when an admin creates an investor",
                )

            # Verify that the selected user is an active advisor.
            advisor_stmt = select(User).where(
                User.id == data.advisor_id,
                User.is_active.is_(True),
                User.role == "advisor",
            )

            advisor_result = await db.execute(advisor_stmt)
            advisor = advisor_result.scalar_one_or_none()

            if advisor is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid advisor_id: active advisor not found",
                )

            advisor_id = advisor.id

        else:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only admins and advisors can create investors",
            )

        # ---------------------------------------------------------
        # Create investor
        # ---------------------------------------------------------

        investor = Investor(
            advisor_id=advisor_id,
            client_code=data.client_code,
            full_name=data.full_name,
            email=data.email,
            phone=data.phone,
            age_band=data.age_band,
            risk_category=data.risk_category,
            investment_objective=data.investment_objective,
            segment=data.segment,
            model_portfolio_id=data.model_portfolio_id,
            investment_horizon_years=data.investment_horizon_years,
            kyc_status=data.kyc_status,
        )

        db.add(investor)

        # Flush so investor.id is generated before
        # creating the related portfolio.
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="An investor with this client_code already exists.",
            )

        # ---------------------------------------------------------
        # Initialize primary portfolio container
        # ---------------------------------------------------------

        primary_portfolio = Portfolio(
            investor_id=investor.id,
            name="Primary Portfolio",
            base_currency="INR",
            source="manual",
            is_primary=True,
        )

        db.add(primary_portfolio)

        # ---------------------------------------------------------
        # Commit both investor + primary portfolio atomically
        # ---------------------------------------------------------

        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="An investor with this client_code already exists.",
            )
        except Exception:
            await db.rollback()
            raise

        await db.refresh(investor)

        return investor

    @staticmethod
    async def get_investor_detail(
        db: AsyncSession,
        investor: Investor,
    ) -> InvestorDetailResponse:
        """
        Build detailed investor information including:

        - Primary portfolio
        - Current AUM
        - Latest health score
        - Insight count
        - Last analysis timestamp
        """

        # ---------------------------------------------------------
        # Find primary portfolio
        # ---------------------------------------------------------

        portfolio_stmt = select(Portfolio).where(
            Portfolio.investor_id == investor.id,
            Portfolio.is_primary.is_(True),
        )

        portfolio_result = await db.execute(
            portfolio_stmt
        )

        primary_portfolio = (
            portfolio_result.scalar_one_or_none()
        )

        # Default values when no portfolio/snapshot/analysis exists.
        total_aum = Decimal("0.00")
        health_score = None
        open_insights_count = 0
        last_analysed_at = None

        primary_portfolio_id = (
            primary_portfolio.id
            if primary_portfolio
            else None
        )

        # ---------------------------------------------------------
        # Find latest portfolio snapshot
        # ---------------------------------------------------------

        if primary_portfolio:

            snapshot_stmt = select(
                PortfolioSnapshot
            ).where(
                PortfolioSnapshot.portfolio_id
                == primary_portfolio.id,
                PortfolioSnapshot.is_latest.is_(True),
            )

            snapshot_result = await db.execute(
                snapshot_stmt
            )

            snapshot = (
                snapshot_result.scalar_one_or_none()
            )

            if snapshot:

                # Current portfolio value = AUM.
                total_aum = snapshot.total_current_value

                # -------------------------------------------------
                # Find latest analysis run
                # -------------------------------------------------

                analysis_stmt = (
                    select(AnalysisRun)
                    .where(
                        AnalysisRun.snapshot_id
                        == snapshot.id
                    )
                    .order_by(
                        desc(AnalysisRun.created_at)
                    )
                    .limit(1)
                )

                analysis_result = await db.execute(
                    analysis_stmt
                )

                analysis_run = (
                    analysis_result.scalar_one_or_none()
                )

                if analysis_run:

                    health_score = (
                        analysis_run.health_score
                    )

                    # NOTE:
                    # insights_count represents the analysis
                    # run's total insight count. If the application
                    # requires specifically OPEN insights, this
                    # should later be replaced with a query against
                    # the Insight table filtering status="open".

                    open_insights_count = (
                        analysis_run.insights_count
                    )

                    last_analysed_at = (
                        analysis_run.completed_at
                        or analysis_run.created_at
                    )

        # ---------------------------------------------------------
        # Build response
        # ---------------------------------------------------------

        return InvestorDetailResponse(
            id=investor.id,
            advisor_id=investor.advisor_id,
            client_code=investor.client_code,
            full_name=investor.full_name,
            email=investor.email,
            phone=investor.phone,
            age_band=investor.age_band,
            risk_category=investor.risk_category,
            investment_objective=investor.investment_objective,
            segment=investor.segment,
            model_portfolio_id=investor.model_portfolio_id,
            investment_horizon_years=(
                investor.investment_horizon_years
            ),
            kyc_status=investor.kyc_status,
            is_active=investor.is_active,
            created_at=investor.created_at,
            updated_at=investor.updated_at,
            primary_portfolio_id=primary_portfolio_id,
            total_aum=total_aum,
            health_score=health_score,
            open_insights_count=open_insights_count,
            last_analysed_at=last_analysed_at,
        )

    @staticmethod
    async def update_investor(
        db: AsyncSession,
        investor: Investor,
        data: InvestorUpdate,
    ) -> Investor:
        """
        Partially update an investor.

        Only fields explicitly supplied in the request
        are modified.
        """

        update_dict = data.model_dump(
            exclude_unset=True
        )

        for key, value in update_dict.items():
            setattr(investor, key, value)

        try:
            await db.commit()
        except Exception:
            await db.rollback()
            raise

        await db.refresh(investor)

        return investor