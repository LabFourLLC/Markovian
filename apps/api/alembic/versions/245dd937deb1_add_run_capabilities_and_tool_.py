"""add run capabilities and tool invocations

Revision ID: 245dd937deb1
Revises: ebad5e70327e
Create Date: 2026-12-04 13:04:32.051855
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "245dd937deb1"
down_revision: str | None = "ebad5e70327e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tool_invocations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("tool_name", sa.String(length=120), nullable=False),
        sa.Column("arguments", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("external_ref", sa.String(length=500), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["agent_runs.id"],
            name=op.f("fk_tool_invocations_run_id_agent_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_tool_invocations_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_invocations")),
    )
    op.create_index(
        op.f("ix_tool_invocations_run_id"),
        "tool_invocations",
        ["run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_tool_invocations_tool_name"),
        "tool_invocations",
        ["tool_name"],
        unique=False,
    )
    op.create_index(
        op.f("ix_tool_invocations_workspace_id"),
        "tool_invocations",
        ["workspace_id"],
        unique=False,
    )
    op.add_column(
        "agent_runs",
        sa.Column("capability_token_hash",
                  sa.String(length=64), nullable=True),
    )
    op.add_column(
        "agent_runs",
        sa.Column("capability_expires_at", sa.DateTime(
            timezone=True), nullable=True),
    )
    op.add_column(
        "agent_runs",
        sa.Column(
            "tool_scope",
            sa.JSON(),
            nullable=False,
            server_default="{}",
        ),
    )
    op.create_index(
        op.f("ix_agent_runs_capability_token_hash"),
        "agent_runs",
        ["capability_token_hash"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_agent_runs_capability_token_hash"),
                  table_name="agent_runs")
    op.drop_column("agent_runs", "tool_scope")
    op.drop_column("agent_runs", "capability_expires_at")
    op.drop_column("agent_runs", "capability_token_hash")
    op.drop_index(op.f("ix_tool_invocations_workspace_id"),
                  table_name="tool_invocations")
    op.drop_index(op.f("ix_tool_invocations_tool_name"),
                  table_name="tool_invocations")
    op.drop_index(op.f("ix_tool_invocations_run_id"),
                  table_name="tool_invocations")
    op.drop_table("tool_invocations")
