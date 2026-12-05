"""add pull request synchronization and run provenance

Revision ID: 7c1a9f2b4d10
Revises: 4e4fcc068969
Create Date: 2026-12-05 07:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "7c1a9f2b4d10"
down_revision: str | None = "4e4fcc068969"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_runs",
        sa.Column("agent_slug", sa.String(length=100),
                  nullable=False, server_default=""),
    )
    op.add_column("agent_runs", sa.Column(
        "approval_artifact_id", sa.Uuid(), nullable=True))
    op.add_column("agent_runs", sa.Column(
        "pull_request_id", sa.Uuid(), nullable=True))
    op.add_column("agent_runs", sa.Column(
        "parent_run_id", sa.Uuid(), nullable=True))
    op.add_column("agent_runs", sa.Column(
        "retry_of_run_id", sa.Uuid(), nullable=True))
    op.add_column(
        "agent_runs",
        sa.Column("plan_snapshot", sa.Text(),
                  nullable=False, server_default=""),
    )
    op.add_column(
        "agent_runs",
        sa.Column("plan_content_hash", sa.String(length=64),
                  nullable=False, server_default=""),
    )
    op.add_column(
        "agent_runs", sa.Column("cancel_requested_at",
                                sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index("ix_agent_runs_agent_slug", "agent_runs", ["agent_slug"])
    op.create_index("ix_agent_runs_approval_artifact_id",
                    "agent_runs", ["approval_artifact_id"])
    op.create_index("ix_agent_runs_pull_request_id",
                    "agent_runs", ["pull_request_id"])
    op.create_index("ix_agent_runs_parent_run_id",
                    "agent_runs", ["parent_run_id"])
    op.create_index("ix_agent_runs_retry_of_run_id",
                    "agent_runs", ["retry_of_run_id"])
    op.create_foreign_key(
        "fk_agent_runs_parent_run_id",
        "agent_runs",
        "agent_runs",
        ["parent_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_agent_runs_retry_of_run_id",
        "agent_runs",
        "agent_runs",
        ["retry_of_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.execute(
        """
        UPDATE agent_runs
        SET agent_slug = agent_definitions.slug
        FROM agent_definitions
        WHERE agent_runs.agent_definition_id = agent_definitions.id
        """
    )

    op.add_column(
        "webhook_deliveries",
        sa.Column("processing_attempts", sa.Integer(),
                  nullable=False, server_default="0"),
    )
    op.add_column("webhook_deliveries", sa.Column(
        "processing_error", sa.Text(), nullable=True))
    op.add_column(
        "webhook_deliveries",
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_webhook_deliveries_status",
                    "webhook_deliveries", ["status"])

    op.create_table(
        "external_pull_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("issue_id", sa.Uuid(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("external_id", sa.String(length=300), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("url", sa.String(length=1000), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("state", sa.String(length=30), nullable=False),
        sa.Column("is_draft", sa.Boolean(), nullable=False),
        sa.Column("merged", sa.Boolean(), nullable=False),
        sa.Column("head_branch", sa.String(length=300), nullable=False),
        sa.Column("base_branch", sa.String(length=300), nullable=False),
        sa.Column("head_sha", sa.String(length=100), nullable=False),
        sa.Column("review_status", sa.String(length=30), nullable=False),
        sa.Column("checks_status", sa.String(length=30), nullable=False),
        sa.Column("checks_summary", sa.JSON(), nullable=False),
        sa.Column("provider_created_at", sa.DateTime(
            timezone=True), nullable=True),
        sa.Column("provider_updated_at", sa.DateTime(
            timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["integration_connections.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["issue_id"], ["issues.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["repository_id"], ["external_resources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["run_id"], ["agent_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("repository_id", "number",
                            name="uq_pull_request_repository_number"),
    )
    for column in (
        "workspace_id",
        "project_id",
        "issue_id",
        "run_id",
        "connection_id",
        "repository_id",
        "number",
        "state",
    ):
        op.create_index(
            f"ix_external_pull_requests_{column}",
            "external_pull_requests",
            [column],
        )

    op.create_table(
        "external_pull_request_checks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("pull_request_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(length=300), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("conclusion", sa.String(length=50), nullable=True),
        sa.Column("url", sa.String(length=1000), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["pull_request_id"], ["external_pull_requests.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "pull_request_id", "external_id", name="uq_pull_request_check_external"
        ),
    )
    op.create_index(
        "ix_external_pull_request_checks_pull_request_id",
        "external_pull_request_checks",
        ["pull_request_id"],
    )

    op.create_table(
        "pull_request_feedback",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("pull_request_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=50), nullable=False),
        sa.Column("external_id", sa.String(length=300), nullable=False),
        sa.Column("author", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("url", sa.String(length=1000), nullable=False),
        sa.Column("path", sa.String(length=1000), nullable=True),
        sa.Column("line", sa.Integer(), nullable=True),
        sa.Column("state", sa.String(length=50), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("provider_created_at", sa.DateTime(
            timezone=True), nullable=True),
        sa.Column("provider_updated_at", sa.DateTime(
            timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["pull_request_id"], ["external_pull_requests.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "pull_request_id",
            "kind",
            "external_id",
            name="uq_pull_request_feedback_external",
        ),
    )
    op.create_index(
        "ix_pull_request_feedback_workspace_id", "pull_request_feedback", [
            "workspace_id"]
    )
    op.create_index(
        "ix_pull_request_feedback_pull_request_id",
        "pull_request_feedback",
        ["pull_request_id"],
    )


def downgrade() -> None:
    op.drop_table("pull_request_feedback")
    op.drop_table("external_pull_request_checks")
    op.drop_table("external_pull_requests")
    op.drop_index("ix_webhook_deliveries_status",
                  table_name="webhook_deliveries")
    op.drop_column("webhook_deliveries", "processed_at")
    op.drop_column("webhook_deliveries", "processing_error")
    op.drop_column("webhook_deliveries", "processing_attempts")
    op.drop_constraint("fk_agent_runs_retry_of_run_id",
                       "agent_runs", type_="foreignkey")
    op.drop_constraint("fk_agent_runs_parent_run_id",
                       "agent_runs", type_="foreignkey")
    for column in (
        "retry_of_run_id",
        "parent_run_id",
        "pull_request_id",
        "approval_artifact_id",
        "agent_slug",
    ):
        op.drop_index(f"ix_agent_runs_{column}", table_name="agent_runs")
    op.drop_column("agent_runs", "cancel_requested_at")
    op.drop_column("agent_runs", "plan_content_hash")
    op.drop_column("agent_runs", "plan_snapshot")
    op.drop_column("agent_runs", "retry_of_run_id")
    op.drop_column("agent_runs", "parent_run_id")
    op.drop_column("agent_runs", "pull_request_id")
    op.drop_column("agent_runs", "approval_artifact_id")
    op.drop_column("agent_runs", "agent_slug")
