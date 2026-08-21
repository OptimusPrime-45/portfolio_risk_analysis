import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Investor(Base):
    __tablename__ = "investors"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    advisor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    client_code: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
        index=True,
    )

    full_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    email: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    phone: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    age_band: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    risk_category: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    investment_objective: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    segment: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    model_portfolio_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("model_portfolios.id", ondelete="SET NULL"),
        nullable=True,
    )

    investment_horizon_years: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    kyc_status: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    advisor = relationship(
        "User",
        back_populates="investors",
        foreign_keys=[advisor_id],
    )

    model_portfolio = relationship(
        "ModelPortfolio",
        back_populates="investors",
    )

    portfolios = relationship(
        "Portfolio",
        back_populates="investor",
        cascade="all, delete-orphan",
    )

    goals = relationship(
        "Goal",
        back_populates="investor",
        cascade="all, delete-orphan",
    )