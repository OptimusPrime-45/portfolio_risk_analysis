"""create goal projections and candidate pricings (TICKET-6)

Adds the persisted output of the goal pass:

  * goal_projections   - P(goal) plus the outcome distribution, per (run, goal)
  * candidate_pricings - what each candidate move was worth on that run

and two nullable columns on analysis_runs recording WHY a run produced no
projection, so "no number" is explainable rather than blank.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-08-21

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "analysis_runs",
        sa.Column("projection_status", sa.String(length=30), nullable=True),
    )
    op.add_column(
        "analysis_runs",
        sa.Column("projection_note", sa.Text(), nullable=True),
    )

    op.create_table(
        "goal_projections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("analysis_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("goal_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("investor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assumption_set_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("assumption_set_version", sa.Integer(), nullable=True),
        sa.Column("probability", sa.Numeric(7, 4), nullable=False),
        sa.Column("median_wealth", sa.Numeric(18, 2), nullable=False),
        sa.Column("p5_wealth", sa.Numeric(18, 2), nullable=False),
        sa.Column("p95_wealth", sa.Numeric(18, 2), nullable=False),
        sa.Column("expected_terminal_wealth", sa.Numeric(18, 2), nullable=True),
        sa.Column("method", sa.String(length=30), nullable=False),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column("n_paths", sa.Integer(), nullable=True),
        sa.Column("horizon_years", sa.Integer(), nullable=False),
        sa.Column("target_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("annual_contribution", sa.Numeric(18, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["analysis_run_id"], ["analysis_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["goal_id"], ["goals.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["investor_id"], ["investors.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assumption_set_id"], ["assumption_sets.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("analysis_run_id", "goal_id", name="uq_goal_projection_run_goal"),
        sa.CheckConstraint("probability >= 0 AND probability <= 1",
                           name="ck_goal_projection_probability_range"),
        sa.CheckConstraint("horizon_years >= 0", name="ck_goal_projection_horizon_non_negative"),
    )
    op.create_index("ix_goal_projections_run", "goal_projections", ["analysis_run_id"])
    op.create_index("ix_goal_projections_goal", "goal_projections", ["goal_id"])
    op.create_index("ix_goal_projections_investor", "goal_projections", ["investor_id"])

    op.create_table(
        "candidate_pricings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("analysis_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("goal_projection_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("insight_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("rule_code", sa.String(length=100), nullable=False),
        sa.Column("dimension", sa.String(length=50), nullable=False),
        sa.Column("dimension_value", sa.String(length=255), nullable=False),
        sa.Column("move_kind", sa.String(length=30), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("probability_before", sa.Numeric(7, 4), nullable=False),
        sa.Column("probability_after", sa.Numeric(7, 4), nullable=False),
        sa.Column("delta_probability", sa.Numeric(7, 4), nullable=False),
        sa.Column("volatility_before", sa.Numeric(10, 6), nullable=False),
        sa.Column("volatility_after", sa.Numeric(10, 6), nullable=False),
        sa.Column("concentration_before", sa.Numeric(7, 5), nullable=False),
        sa.Column("concentration_after", sa.Numeric(7, 5), nullable=False),
        sa.Column("is_eligible", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("ineligible_reason", sa.Text(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("move_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False,
                  server_default="{}"),
        sa.Column("rank", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["analysis_run_id"], ["analysis_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["goal_projection_id"], ["goal_projections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["insight_id"], ["insights.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_candidate_pricings_run", "candidate_pricings", ["analysis_run_id"])
    op.create_index("ix_candidate_pricings_projection", "candidate_pricings", ["goal_projection_id"])


def downgrade() -> None:
    op.drop_index("ix_candidate_pricings_projection", table_name="candidate_pricings")
    op.drop_index("ix_candidate_pricings_run", table_name="candidate_pricings")
    op.drop_table("candidate_pricings")

    op.drop_index("ix_goal_projections_investor", table_name="goal_projections")
    op.drop_index("ix_goal_projections_goal", table_name="goal_projections")
    op.drop_index("ix_goal_projections_run", table_name="goal_projections")
    op.drop_table("goal_projections")

    op.drop_column("analysis_runs", "projection_note")
    op.drop_column("analysis_runs", "projection_status")
