import uuid
from datetime import date
from decimal import Decimal
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.analysis import AnalysisRun
from app.models.config import ModelPortfolio
from app.models.goal import Goal
from app.models.investor import Investor
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.models.user import User
from app.repositories.investor_repo import InvestorRepository
from app.schemas.investor import (
    InvestorCreate,
    InvestorDetailResponse,
    InvestorListItemResponse,
    InvestorUpdate,
)


class InvestorService:

    @staticmethod
    async def list_investors(
        db: AsyncSession,
        current_user: User,
        search: Optional[str] = None,
        advisor_id: Optional[uuid.UUID] = None,
        segment: Optional[str] = None,
        risk_category: Optional[str] = None,
        kyc_status: Optional[str] = None,
        limit: int = 50,
        skip: int = 0,
    ) -> List[InvestorListItemResponse]:
        """
        Return investors accessible to the current user with summary rollups
        (AUM, health score, open insights, primary portfolio, and assigned advisor).

        Advisors see only their assigned book.
        Admins can see all investors or filter by advisor_id.
        """
        # Explicit role authorization
        if current_user.role not in {"admin", "advisor"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User does not have permission to access investors",
            )

        repo = InvestorRepository(db)
        items = await repo.list_investors(
            current_user=current_user,
            search=search,
            advisor_id=advisor_id,
            segment=segment,
            risk_category=risk_category,
            kyc_status=kyc_status,
            limit=limit,
            skip=skip,
        )

        responses = []
        for inv, primary_port, latest_snap, latest_run, advisor in items:
            total_aum = latest_snap.total_current_value if latest_snap else Decimal("0.00")
            health_score = latest_run.health_score if latest_run else None
            open_insights_count = latest_run.insights_count if latest_run else 0
            last_analysed_at = (latest_run.completed_at or latest_run.created_at) if latest_run else None
            advisor_name = advisor.full_name if advisor else None

            responses.append(
                InvestorListItemResponse(
                    id=inv.id,
                    advisor_id=inv.advisor_id,
                    client_code=inv.client_code,
                    full_name=inv.full_name,
                    email=inv.email,
                    phone=inv.phone,
                    age_band=inv.age_band,
                    risk_category=inv.risk_category,
                    investment_objective=inv.investment_objective,
                    segment=inv.segment,
                    model_portfolio_id=inv.model_portfolio_id,
                    investment_horizon_years=inv.investment_horizon_years,
                    kyc_status=inv.kyc_status,
                    is_active=inv.is_active,
                    created_at=inv.created_at,
                    updated_at=inv.updated_at,
                    primary_portfolio_id=primary_port.id if primary_port else None,
                    total_aum=total_aum,
                    health_score=health_score,
                    open_insights_count=open_insights_count,
                    last_analysed_at=last_analysed_at,
                    advisor_name=advisor_name,
                )
            )

        return responses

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
        # Resolve Model Portfolio
        # ---------------------------------------------------------
        model_portfolio_id = data.model_portfolio_id
        if model_portfolio_id is None:
            model_stmt = (
                select(ModelPortfolio.id)
                .where(
                    ModelPortfolio.risk_category == data.risk_category,
                    ModelPortfolio.is_active.is_(True),
                )
                .order_by(desc(ModelPortfolio.version))
                .limit(1)
            )
            model_res = await db.execute(model_stmt)
            model_portfolio_id = model_res.scalar_one_or_none()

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
            model_portfolio_id=model_portfolio_id,
            investment_horizon_years=data.investment_horizon_years or 10,
            kyc_status=data.kyc_status or "verified",
        )

        db.add(investor)

        # Flush so investor.id is generated before
        # creating the related portfolio and goal.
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
        # Initialize primary financial goal for simulation & triage
        # ---------------------------------------------------------
        target_years = data.investment_horizon_years or 10
        target_date = date(date.today().year + target_years, 8, 21)
        primary_goal = Goal(
            investor_id=investor.id,
            name="Retirement corpus",
            goal_type="retirement",
            target_amount=Decimal("3500000.00"),
            target_date=target_date,
            annual_contribution=Decimal("180000.00"),
            priority=1,
            is_active=True,
            created_by=current_user.id,
        )
        db.add(primary_goal)

        # ---------------------------------------------------------
        # Create / sync login User account for the investor
        # ---------------------------------------------------------
        if data.email:
            user_stmt = select(User).where(User.email == data.email)
            user_res = await db.execute(user_stmt)
            existing_user = user_res.scalar_one_or_none()

            if existing_user is None:
                login_user = User(
                    email=data.email,
                    password_hash=hash_password(data.password or "password123"),
                    full_name=data.full_name,
                    role="investor",
                    phone=data.phone,
                    is_active=True,
                )
                db.add(login_user)
            elif data.password:
                existing_user.password_hash = hash_password(data.password)
                existing_user.full_name = data.full_name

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

        Only fields explicitly supplied in the request are modified.
        If risk category, model portfolio, or horizon changes, automatically
        triggers re-analysis for the primary portfolio.
        """

        update_dict = data.model_dump(
            exclude_unset=True
        )

        for key, value in update_dict.items():
            setattr(investor, key, value)

        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Integrity error: please check that model_portfolio_id or email is valid and unique.",
            )
        except Exception:
            await db.rollback()
            raise

        await db.refresh(investor)

        # If risk profile, model portfolio or investment horizon changed, re-analyse primary portfolio
        if any(k in update_dict for k in ("risk_category", "model_portfolio_id", "investment_horizon_years")):
            try:
                from app.services.analysis_service import AnalysisService
                port_stmt = select(Portfolio).where(Portfolio.investor_id == investor.id, Portfolio.is_primary.is_(True))
                port_res = await db.execute(port_stmt)
                primary_port = port_res.scalar_one_or_none()
                if primary_port:
                    analysis_service = AnalysisService(db)
                    await analysis_service.run_analysis(
                        portfolio_id=str(primary_port.id),
                        advisor_id=str(investor.advisor_id),
                        trigger_type="investor_profile_update",
                    )
            except Exception:
                # Analysis failure should not roll back the profile update
                pass

        return investor