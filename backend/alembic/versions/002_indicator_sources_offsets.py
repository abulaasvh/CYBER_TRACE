"""Add sources and offsets to indicators, and extraction_mode to complaints.

Revision ID: 002_indicator_sources_offsets
Revises: 001_initial
Create Date: 2026-12-12
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "002_indicator_sources_offsets"
down_revision: Union[str, None] = "001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "complaints",
        sa.Column("extraction_mode", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "indicators",
        sa.Column("sources", sa.JSON(), nullable=True),
    )
    op.add_column(
        "indicators",
        sa.Column("offsets", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("indicators", "offsets")
    op.drop_column("indicators", "sources")
    op.drop_column("complaints", "extraction_mode")
