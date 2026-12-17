"""Create website_scans table replacing scan_results with extended passive inspection fields.

Revision ID: 004_website_scans
Revises: 003_known_domains_and_campaigns
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "004_website_scans"
down_revision: Union[str, None] = "003_known_domains_and_campaigns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_scan_results_complaint_id", table_name="scan_results")
    op.drop_table("scan_results")

    op.create_table(
        "website_scans",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("complaint_id", sa.Integer(), nullable=True),
        sa.Column("indicator_id", sa.Integer(), nullable=True),
        sa.Column("original_url", sa.String(length=512), nullable=False),
        sa.Column("final_url", sa.String(length=512), nullable=True),
        sa.Column("protocol", sa.String(length=16), nullable=False, server_default="http"),
        sa.Column("redirect_chain", sa.JSON(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("page_title", sa.String(length=256), nullable=True),
        sa.Column("visible_text", sa.Text(), nullable=True),
        sa.Column("meta_tags", sa.JSON(), nullable=True),
        sa.Column("html_snapshot_path", sa.String(length=512), nullable=True),
        sa.Column("html_sha256", sa.String(length=64), nullable=True),
        sa.Column("screenshot_path", sa.String(length=512), nullable=True),
        sa.Column("screenshot_sha256", sa.String(length=64), nullable=True),
        sa.Column("login_elements", sa.JSON(), nullable=True),
        sa.Column("registration_elements", sa.JSON(), nullable=True),
        sa.Column("payment_elements", sa.JSON(), nullable=True),
        sa.Column("contact_info", sa.JSON(), nullable=True),
        sa.Column("suspicious_claims", sa.JSON(), nullable=True),
        sa.Column("failure_reason", sa.String(length=64), nullable=True),
        sa.Column("failure_detail", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["indicator_id"], ["indicators.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_website_scans_complaint_id", "website_scans", ["complaint_id"])


def downgrade() -> None:
    op.drop_index("ix_website_scans_complaint_id", table_name="website_scans")
    op.drop_table("website_scans")

    op.create_table(
        "scan_results",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("complaint_id", sa.Integer(), nullable=False),
        sa.Column("indicator_id", sa.Integer(), nullable=True),
        sa.Column("original_url", sa.String(length=512), nullable=False),
        sa.Column("final_url", sa.String(length=512), nullable=True),
        sa.Column("redirect_chain", sa.JSON(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("page_title", sa.String(length=256), nullable=True),
        sa.Column("visible_text", sa.Text(), nullable=True),
        sa.Column("html_snapshot_path", sa.String(length=512), nullable=True),
        sa.Column("html_sha256", sa.String(length=64), nullable=True),
        sa.Column("screenshot_path", sa.String(length=512), nullable=True),
        sa.Column("screenshot_sha256", sa.String(length=64), nullable=True),
        sa.Column("login_elements", sa.JSON(), nullable=True),
        sa.Column("payment_elements", sa.JSON(), nullable=True),
        sa.Column("failure_reason", sa.String(length=64), nullable=True),
        sa.Column("failure_detail", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scan_results_complaint_id", "scan_results", ["complaint_id"])
