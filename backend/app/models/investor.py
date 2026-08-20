"""``investors`` - the advisor's client book."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import constants as C
from app.db.base import BaseModel
from app.models.user import (
    age_band_enum,
    investment_objective_enum,
    kyc_status_enum,
    risk_category_enum,
    segment_enum,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.models.batch import IngestionJob
    from app.models.bonus import Report
    from app.models.config import ModelPortfolio
    from app.models.insight import Insight
    from app.models.portfolio import Portfolio
    from app.models.user import User


class Investor(BaseModel):
    __tablename__ = "investors"
    __table_args__ = (
        Index("ix_investors_advisor_id_is_active", "advisor_id", "is_active"),
        Index("ix_investors_segment_risk_category", "segment", "risk_category"),
    )

    advisor_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    client_code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    age_band: Mapped[C.AgeBand] = mapped_column(age_band_enum, nullable=False)
    risk_category: Mapped[C.RiskCategory] = mapped_column(risk_category_enum, nullable=False)
    investment_objective: Mapped[Optional[C.InvestmentObjective]] = mapped_column(
        investment_objective_enum, nullable=True
    )
    segment: Mapped[C.Segment] = mapped_column(segment_enum, nullable=False)
    model_portfolio_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("model_portfolios.id", ondelete="SET NULL"),
        nullable=True,
    )
    investment_horizon_years: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    kyc_status: Mapped[Optional[C.KycStatus]] = mapped_column(kyc_status_enum, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    # -- relationships ------------------------------------------------------
    advisor: Mapped["User"] = relationship("User", back_populates="investors")
    model_portfolio: Mapped[Optional["ModelPortfolio"]] = relationship(
        "ModelPortfolio", back_populates="investors"
    )
    portfolios: Mapped[list["Portfolio"]] = relationship(
        "Portfolio", back_populates="investor", cascade="all, delete-orphan"
    )
    insights: Mapped[list["Insight"]] = relationship("Insight", back_populates="investor")
    ingestion_jobs: Mapped[list["IngestionJob"]] = relationship(
        "IngestionJob", back_populates="investor"
    )
    reports: Mapped[list["Report"]] = relationship(
        "Report", back_populates="investor", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Investor {self.client_code} {self.full_name}>"
