"""Extend domain_intel, payment_intel, and campaigns for Module 5 intelligence and infrastructure correlation.

Revision ID: 005_domain_payment_infra
Revises: 004_website_scans
Create Date: 2026-12-14
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "005_domain_payment_infra"
down_revision: Union[str, None] = "004_website_scans"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "campaigns",
        sa.Column("cluster_kind", sa.String(length=32), nullable=False, server_default="complaint_campaign"),
    )
    op.create_index("ix_campaigns_cluster_kind", "campaigns", ["cluster_kind"])

    # Extend domain_intel
    op.add_column("domain_intel", sa.Column("status", sa.String(length=64), nullable=True))
    op.add_column("domain_intel", sa.Column("abuse_email", sa.String(length=160), nullable=True))
    op.add_column("domain_intel", sa.Column("legal_email", sa.String(length=160), nullable=True))
    op.add_column("domain_intel", sa.Column("txt_records", sa.JSON(), nullable=True))
    op.add_column("domain_intel", sa.Column("aaaa_records", sa.JSON(), nullable=True))
    op.add_column("domain_intel", sa.Column("cdn_proxy", sa.Boolean(), nullable=False, server_default="0"))
    op.add_column("domain_intel", sa.Column("privacy_protected", sa.Boolean(), nullable=False, server_default="0"))
    op.add_column("domain_intel", sa.Column("ssl_serial", sa.String(length=128), nullable=True))
    op.add_column("domain_intel", sa.Column("ssl_fingerprint", sa.String(length=128), nullable=True))
    op.add_column("domain_intel", sa.Column("history", sa.JSON(), nullable=True))
    op.add_column(
        "domain_intel",
        sa.Column("source", sa.String(length=160), nullable=False, server_default="Simulated Fixture"),
    )
    op.add_column("domain_intel", sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default="1"))
    op.add_column("domain_intel", sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=True))

    # Recreate payment_intel cleanly (no rows yet prior to Module 5)
    op.drop_index("ix_payment_intel_complaint_id", table_name="payment_intel")
    op.drop_table("payment_intel")

    op.create_table(
        "payment_intel",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("complaint_id", sa.Integer(), nullable=True),
        sa.Column("scan_id", sa.Integer(), nullable=True),
        sa.Column("payment_modes", sa.JSON(), nullable=True),
        sa.Column("gateway_detected", sa.String(length=120), nullable=True),
        sa.Column("gateway_domain", sa.String(length=255), nullable=True),
        sa.Column("upi_ids", sa.JSON(), nullable=True),
        sa.Column("beneficiaries", sa.JSON(), nullable=True),
        sa.Column("beneficiary_visible", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("qr_beneficiary_visible", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("anonymous_payment_indicator", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("suspicious_payment_indicator", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("illegal_gateway_indicator", sa.String(length=32), nullable=False, server_default="Requires Verification"),
        sa.Column("red_flags", sa.JSON(), nullable=True),
        sa.Column("red_flag_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("applicable_weight", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("triggered_weight", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("payment_risk_percentage", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="Pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["scan_id"], ["website_scans.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scan_id"),
    )
    op.create_index("ix_payment_intel_complaint_id", "payment_intel", ["complaint_id"])
    op.create_index("ix_payment_intel_scan_id", "payment_intel", ["scan_id"])


def downgrade() -> None:
    op.drop_index("ix_payment_intel_scan_id", table_name="payment_intel")
    op.drop_index("ix_payment_intel_complaint_id", table_name="payment_intel")
    op.drop_table("payment_intel")
    op.create_table(
        "payment_intel",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("complaint_id", sa.Integer(), nullable=False),
        sa.Column("scan_id", sa.Integer(), nullable=True),
        sa.Column("payment_modes", sa.JSON(), nullable=True),
        sa.Column("gateway_detected", sa.String(length=120), nullable=True),
        sa.Column("upi_ids", sa.JSON(), nullable=True),
        sa.Column("red_flags", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_payment_intel_complaint_id", "payment_intel", ["complaint_id"])

    for col in (
        "retrieved_at",
        "is_simulated",
        "source",
        "history",
        "ssl_fingerprint",
        "ssl_serial",
        "privacy_protected",
        "cdn_proxy",
        "aaaa_records",
        "txt_records",
        "legal_email",
        "abuse_email",
        "status",
    ):
        op.drop_column("domain_intel", col)

    op.drop_index("ix_campaigns_cluster_kind", table_name="campaigns")
    op.drop_column("campaigns", "cluster_kind")
