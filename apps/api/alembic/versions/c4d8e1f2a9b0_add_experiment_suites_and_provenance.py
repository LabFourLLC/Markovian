"""add experiment suites and richer provenance

Revision ID: c4d8e1f2a9b0
Revises: b7e2c9a4f601
Create Date: 2026-12-06 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c4d8e1f2a9b0"
down_revision: str | None = "b7e2c9a4f601"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("artifacts", sa.Column("deliverable_id", sa.Uuid(), nullable=True))
    op.add_column("artifacts", sa.Column("external_job_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_artifacts_deliverable_id",
        "artifacts",
        "deliverables",
        ["deliverable_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_artifacts_deliverable_id", "artifacts", ["deliverable_id"])
    op.create_index("ix_artifacts_external_job_id", "artifacts", ["external_job_id"])
    op.create_unique_constraint(
        "uq_artifact_deliverable_job",
        "artifacts",
        ["deliverable_id", "external_job_id"],
    )
    # Preserve the identity of result artifacts written before this column
    # existed so the next reconciliation updates rather than duplicates them.
    op.execute(
        """
        UPDATE artifacts
        SET external_job_id = (artifact_metadata::jsonb ->> 'external_job_id')::uuid
        WHERE external_job_id IS NULL
          AND artifact_metadata::jsonb ? 'external_job_id'
          AND (artifact_metadata::jsonb ->> 'external_job_id') ~*
              '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        """
    )

    op.add_column("external_jobs", sa.Column("suite_artifact_id", sa.Uuid(), nullable=True))
    op.add_column(
        "external_jobs",
        sa.Column(
            "suite_case_key",
            sa.String(length=100),
            nullable=False,
            server_default="",
        ),
    )
    op.add_column(
        "external_jobs",
        sa.Column(
            "suite_spec_hash",
            sa.String(length=64),
            nullable=False,
            server_default="",
        ),
    )
    op.add_column(
        "external_jobs",
        sa.Column(
            "suite_spec_snapshot",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )
    op.add_column(
        "external_jobs",
        sa.Column(
            "case_parameters",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )
    op.add_column(
        "external_jobs",
        sa.Column(
            "provider_url",
            sa.String(length=1000),
            nullable=False,
            server_default="",
        ),
    )
    op.add_column(
        "external_jobs",
        sa.Column(
            "cost_source",
            sa.String(length=50),
            nullable=False,
            server_default="hardware_estimate",
        ),
    )
    op.add_column(
        "external_jobs",
        sa.Column(
            "output_artifacts",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )
    op.alter_column(
        "external_jobs",
        "actual_cost_usd",
        existing_type=sa.Float(),
        nullable=True,
    )
    # Historically this column mirrored the estimate. Clear it so only a real
    # provider-billing reconciliation can populate actual cost.
    op.execute("UPDATE external_jobs SET actual_cost_usd = NULL")
    op.create_foreign_key(
        "fk_external_jobs_suite_artifact_id",
        "external_jobs",
        "artifacts",
        ["suite_artifact_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_external_jobs_suite_artifact_id",
        "external_jobs",
        ["suite_artifact_id"],
    )
    op.create_index("ix_external_jobs_suite_case_key", "external_jobs", ["suite_case_key"])
    op.create_index("ix_external_jobs_suite_spec_hash", "external_jobs", ["suite_spec_hash"])


def downgrade() -> None:
    op.drop_index("ix_external_jobs_suite_spec_hash", table_name="external_jobs")
    op.drop_index("ix_external_jobs_suite_case_key", table_name="external_jobs")
    op.drop_index("ix_external_jobs_suite_artifact_id", table_name="external_jobs")
    op.drop_constraint("fk_external_jobs_suite_artifact_id", "external_jobs", type_="foreignkey")
    op.execute("UPDATE external_jobs SET actual_cost_usd = 0 WHERE actual_cost_usd IS NULL")
    op.alter_column(
        "external_jobs",
        "actual_cost_usd",
        existing_type=sa.Float(),
        nullable=False,
    )
    op.drop_column("external_jobs", "output_artifacts")
    op.drop_column("external_jobs", "cost_source")
    op.drop_column("external_jobs", "provider_url")
    op.drop_column("external_jobs", "case_parameters")
    op.drop_column("external_jobs", "suite_spec_snapshot")
    op.drop_column("external_jobs", "suite_spec_hash")
    op.drop_column("external_jobs", "suite_case_key")
    op.drop_column("external_jobs", "suite_artifact_id")

    op.drop_constraint("uq_artifact_deliverable_job", "artifacts", type_="unique")
    op.drop_index("ix_artifacts_external_job_id", table_name="artifacts")
    op.drop_index("ix_artifacts_deliverable_id", table_name="artifacts")
    op.drop_constraint("fk_artifacts_deliverable_id", "artifacts", type_="foreignkey")
    op.drop_column("artifacts", "external_job_id")
    op.drop_column("artifacts", "deliverable_id")
