"""add agent model override

Revision ID: d4e5f6a7b8c9
Revises: c4d8e1f2a9b0
Create Date: 2026-12-08 12:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: str | None = "c4d8e1f2a9b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_definitions",
        sa.Column("model_override", sa.String(length=300), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_definitions", "model_override")
