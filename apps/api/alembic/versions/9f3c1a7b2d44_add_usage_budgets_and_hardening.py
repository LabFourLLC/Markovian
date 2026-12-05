"""add run budgets, usage accounting, and hardening support

Revision ID: 9f3c1a7b2d44
Revises: 7c1a9f2b4d10
Create Date: 2026-12-05 14:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "9f3c1a7b2d44"
down_revision: str | None = "7c1a9f2b4d10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_runs",
        sa.Column("budget", sa.JSON(), nullable=False, server_default="{}"),
    )
    op.create_table(
        "run_usage_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=300), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("reasoning_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "sequence"),
    )
    op.create_index("ix_run_usage_events_workspace_id", "run_usage_events", ["workspace_id"])
    op.create_index("ix_run_usage_events_run_id", "run_usage_events", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_run_usage_events_run_id", table_name="run_usage_events")
    op.drop_index("ix_run_usage_events_workspace_id", table_name="run_usage_events")
    op.drop_table("run_usage_events")
    op.drop_column("agent_runs", "budget")
