import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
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


class GoalProjection(Base):
    """
    The goal-probability result for one (analysis run, goal).

    This is the persisted artifact that makes before/after comparison work: two
    runs over the same snapshot with different assumption sets each carry their
    own projection, so the delta is a lookup rather than a recomputation.

    Every row records the assumption set version and the seed that produced it -
    an unexplainable probability is worse than no probability.
    """

    __tablename__ = "goal_projections"
    __table_args__ = (
        UniqueConstraint("analysis_run_id", "goal_id", name="uq_goal_projection_run_goal"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    goal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("goals.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    investor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("investors.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    assumption_set_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assumption_sets.id", ondelete="SET NULL"),
        nullable=True,
    )
    assumption_set_version: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Probability as a fraction in [0, 1] at 4dp - 0.8761, not 87.61.
    probability: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)

    median_wealth: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    p5_wealth: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    p95_wealth: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    expected_terminal_wealth: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)

    method: Mapped[str] = mapped_column(String(30), nullable=False)      # analytic | monte_carlo
    seed: Mapped[int] = mapped_column(BigInteger, nullable=False)
    n_paths: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Goal inputs as they stood at run time, so a later goal edit cannot
    # retro-change what this run was measured against.
    horizon_years: Mapped[int] = mapped_column(Integer, nullable=False)
    target_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    annual_contribution: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    candidates = relationship(
        "CandidatePricing",
        back_populates="projection",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class CandidatePricing(Base):
    """
    What one candidate move was worth on this run.

    `is_eligible` is decided by RISK, never by delta-P: a move that raises
    portfolio volatility is refused however good its probability change looks,
    because for a client behind their goal added risk raises P(goal). Storing
    both the flag and the reason means the UI can show why an obvious-looking
    action was not recommended.
    """

    __tablename__ = "candidate_pricings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    goal_projection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("goal_projections.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    #: Links the priced action back to the rule finding that produced it, so the
    #: advisor can see the threshold breach behind the number.
    insight_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("insights.id", ondelete="SET NULL"), nullable=True,
    )

    rule_code: Mapped[str] = mapped_column(String(100), nullable=False)
    dimension: Mapped[str] = mapped_column(String(50), nullable=False)
    dimension_value: Mapped[str] = mapped_column(String(255), nullable=False)
    move_kind: Mapped[str] = mapped_column(String(30), nullable=False)  # intra_class | cross_class
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    probability_before: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    probability_after: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    delta_probability: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)

    volatility_before: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)
    volatility_after: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)
    concentration_before: Mapped[Decimal] = mapped_column(Numeric(7, 5), nullable=False)
    concentration_after: Mapped[Decimal] = mapped_column(Numeric(7, 5), nullable=False)

    is_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    ineligible_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)

    #: Full sell/buy legs, so the advisor's simulator can replay the exact move.
    move_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    rank: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    projection = relationship("GoalProjection", back_populates="candidates")
