"""Add known_domains table and campaign clustering fields.

Revision ID: 003_known_domains_and_campaigns
Revises: 002_indicator_sources_offsets
Create Date: 2026-12-12
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "003_known_domains_and_campaigns"
down_revision: Union[str, None] = "002_indicator_sources_offsets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "known_domains",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("reported_date", sa.String(length=32), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("reliability", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("domain"),
    )
    op.create_index("ix_known_domains_domain", "known_domains", ["domain"])
    op.create_index("ix_known_domains_status", "known_domains", ["status"])

    op.add_column("campaigns", sa.Column("districts", sa.JSON(), nullable=True))
    op.add_column("campaigns", sa.Column("member_complaint_ids", sa.JSON(), nullable=True))
    op.add_column("campaigns", sa.Column("shared_indicators", sa.JSON(), nullable=True))
    op.add_column("correlation_edges", sa.Column("weight", sa.Float(), nullable=False, server_default="0.5"))


def downgrade() -> None:
    op.drop_column("correlation_edges", "weight")
    op.drop_column("campaigns", "shared_indicators")
    op.drop_column("campaigns", "member_complaint_ids")
    op.drop_column("campaigns", "districts")
    op.drop_index("ix_known_domains_status", table_name="known_domains")
    op.drop_index("ix_known_domains_domain", table_name="known_domains")
    op.drop_table("known_domains")
