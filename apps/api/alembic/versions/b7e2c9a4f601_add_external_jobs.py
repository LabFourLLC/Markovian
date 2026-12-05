"""add external experiment jobs

Revision ID: b7e2c9a4f601
Revises: 9f3c1a7b2d44
Create Date: 2026-12-05 15:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b7e2c9a4f601"
down_revision: str | None = "9f3c1a7b2d44"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "external_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("issue_id", sa.Uuid(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("artifact_id", sa.Uuid(), nullable=True),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("wandb_connection_id", sa.Uuid(), nullable=True),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("external_id", sa.String(length=300), nullable=False),
        sa.Column("namespace", sa.String(length=200), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("spec_hash", sa.String(length=64), nullable=False),
        sa.Column("spec_snapshot", sa.JSON(), nullable=False),
        sa.Column("hardware_flavor", sa.String(length=100), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False),
        sa.Column("actual_cost_usd", sa.Float(), nullable=False),
        sa.Column("logs_tail", sa.Text(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("result_summary", sa.Text(), nullable=False),
        sa.Column("wandb_entity", sa.String(length=200), nullable=False),
        sa.Column("wandb_project", sa.String(length=200), nullable=False),
        sa.Column("wandb_run_id", sa.String(length=200), nullable=False),
        sa.Column("wandb_run_url", sa.String(length=1000), nullable=False),
        sa.Column("script_repository", sa.String(length=400), nullable=False),
        sa.Column("script_branch", sa.String(length=300), nullable=False),
        sa.Column("script_path", sa.String(length=500), nullable=False),
        sa.Column("script_commit_sha", sa.String(length=100), nullable=False),
        sa.Column("script_pr_url", sa.String(length=1000), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["artifact_id"], ["artifacts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["integration_connections.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["issue_id"], ["issues.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["wandb_connection_id"], ["integration_connections.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "idempotency_key", name="uq_external_job_idempotency"),
    )
    for column in (
        "workspace_id",
        "project_id",
        "issue_id",
        "run_id",
        "artifact_id",
        "connection_id",
        "wandb_connection_id",
        "external_id",
        "status",
    ):
        op.create_index(f"ix_external_jobs_{column}", "external_jobs", [column])


def downgrade() -> None:
    op.drop_index("ix_external_jobs_status", table_name="external_jobs")
    op.drop_index("ix_external_jobs_external_id", table_name="external_jobs")
    op.drop_index("ix_external_jobs_wandb_connection_id", table_name="external_jobs")
    op.drop_index("ix_external_jobs_connection_id", table_name="external_jobs")
    op.drop_index("ix_external_jobs_artifact_id", table_name="external_jobs")
    op.drop_index("ix_external_jobs_run_id", table_name="external_jobs")
    op.drop_index("ix_external_jobs_issue_id", table_name="external_jobs")
    op.drop_index("ix_external_jobs_project_id", table_name="external_jobs")
    op.drop_index("ix_external_jobs_workspace_id", table_name="external_jobs")
    op.drop_table("external_jobs")
