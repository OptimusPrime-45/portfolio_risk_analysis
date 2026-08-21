import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class AssumptionSet(Base):
    """
    A versioned set of capital-market assumptions.

    This is the governed input the whole scenario engine reasons from - the
    answer to "where did 87% come from?". It deliberately MIRRORS the versioning
    pattern of rule_configs (version / effective_from / superseded_by_id, never
    destructively updated, every write audit-logged) without sharing that table:
    rule_configs is keyed by rule_code, whereas assumptions are per-asset-class
    and global. Forcing them in would have invented a fake rule.

    correlations_json holds the asset-class correlation matrix as
    {"equity|debt": 0.15, ...}. A 4x4 symmetric matrix does not justify its own
    table, and JSONB keeps a whole version in one row.
    """

    __tablename__ = "assumption_sets"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    # Concentration volatility premium coefficient (see engine/scenario).
    concentration_k: Mapped[Decimal] = mapped_column(
        Numeric(6, 4),
        nullable=False,
        default=Decimal("0.5"),
        server_default="0.5",
    )

    correlations_json: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assumption_sets.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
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

    entries = relationship(
        "AssumptionEntry",
        back_populates="assumption_set",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class AssumptionEntry(Base):
    """
    One asset class's return and volatility within an assumption set.

    Percentage points, matching the threshold convention used throughout the
    rules engine (Readme S16): 11.0 means 11% p.a.
    """

    __tablename__ = "assumption_entries"
    __table_args__ = (
        UniqueConstraint(
            "assumption_set_id",
            "asset_class",
            name="uq_assumption_entry_set_asset_class",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    assumption_set_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assumption_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    asset_class: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    expected_return_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2),
        nullable=False,
    )

    volatility_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    assumption_set = relationship(
        "AssumptionSet",
        back_populates="entries",
    )
