"""add pdf fields on analysis_jobs

Revision ID: 0002_pdf
Revises: 0001_initial
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_pdf"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("analysis_jobs", sa.Column("pdf_object_key", sa.String(length=512), nullable=True))
    op.add_column("analysis_jobs", sa.Column("pdf_sha256", sa.String(length=64), nullable=True))
    op.add_column(
        "analysis_jobs",
        sa.Column("pdf_generated_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("analysis_jobs", "pdf_generated_at")
    op.drop_column("analysis_jobs", "pdf_sha256")
    op.drop_column("analysis_jobs", "pdf_object_key")
