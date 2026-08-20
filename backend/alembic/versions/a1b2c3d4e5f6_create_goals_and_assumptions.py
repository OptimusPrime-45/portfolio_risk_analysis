"""create goals and assumption sets (TICKET-2)

Adds the two governed entities the goal-probability triage layer needs:

  * goals             - what each investor is trying to achieve
  * assumption_sets   - versioned capital-market assumptions
  * assumption_entries- per-asset-class return and volatility

assumption_sets mirrors the rule_configs versioning pattern (version,
effective_from, superseded_by_id) so that changing an assumption creates a new
version rather than destroying the old one.

Revision ID: a1b2c3d4e5f6
Revises: 406f2269ab2d
Create Date: 2026-08-21

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "406f2269ab2d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "goals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("investor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("goal_type", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("target_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=False),
        sa.Column("annual_contribution", sa.Numeric(18, 2), nullable=False,
                  server_default="0"),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["investor_id"], ["investors.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("target_amount > 0", name="ck_goal_target_amount_positive"),
        sa.CheckConstraint("annual_contribution >= 0", name="ck_goal_contribution_non_negative"),
        sa.CheckConstraint("priority >= 1", name="ck_goal_priority_positive"),
    )
    op.create_index("ix_goals_investor_id", "goals", ["investor_id"])

    # One ACTIVE PRIMARY goal per investor. Partial index rather than a plain
    # unique constraint: an investor may hold many goals and many historical
    # (inactive) ones - only the live primary must be unambiguous, because that
    # is the goal the MVP ranks on.
    op.create_index(
        "uq_goals_one_active_primary_per_investor",
        "goals",
        ["investor_id"],
        unique=True,
        postgresql_where=sa.text("priority = 1 AND is_active = true"),
    )

    op.create_table(
        "assumption_sets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("concentration_k", sa.Numeric(6, 4), nullable=False,
                  server_default="0.5"),
        sa.Column("correlations_json", postgresql.JSONB(astext_type=sa.Text()),
                  nullable=False, server_default="{}"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("superseded_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["superseded_by_id"], ["assumption_sets.id"],
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("version >= 1", name="ck_assumption_set_version_positive"),
        sa.CheckConstraint("concentration_k >= 0", name="ck_assumption_set_k_non_negative"),
    )

    # At most one active set at a time - the engine must never have to guess
    # which assumptions produced a number.
    op.create_index(
        "uq_assumption_sets_single_active",
        "assumption_sets",
        ["is_active"],
        unique=True,
        postgresql_where=sa.text("is_active = true"),
    )

    op.create_table(
        "assumption_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("assumption_set_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_class", sa.String(length=30), nullable=False),
        sa.Column("expected_return_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("volatility_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["assumption_set_id"], ["assumption_sets.id"],
                                ondelete="CASCADE"),
        sa.UniqueConstraint("assumption_set_id", "asset_class",
                            name="uq_assumption_entry_set_asset_class"),
        sa.CheckConstraint("volatility_pct >= 0", name="ck_assumption_entry_vol_non_negative"),
    )
    op.create_index("ix_assumption_entries_set_id", "assumption_entries",
                    ["assumption_set_id"])


def downgrade() -> None:
    op.drop_index("ix_assumption_entries_set_id", table_name="assumption_entries")
    op.drop_table("assumption_entries")
    op.drop_index("uq_assumption_sets_single_active", table_name="assumption_sets")
    op.drop_table("assumption_sets")
    op.drop_index("uq_goals_one_active_primary_per_investor", table_name="goals")
    op.drop_index("ix_goals_investor_id", table_name="goals")
    op.drop_table("goals")
