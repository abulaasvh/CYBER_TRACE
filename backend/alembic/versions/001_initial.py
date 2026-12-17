"""Initial CYBERTRACE database schema.

Revision ID: 001_initial
Revises:
Create Date: 2026-12-12
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "upload_batches",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("file_type", sa.String(length=20), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("uploaded_by", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "complaints",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("complaint_ref", sa.String(length=64), nullable=False),
        sa.Column("district", sa.String(length=80), nullable=False),
        sa.Column("category_reported", sa.String(length=120), nullable=False),
        sa.Column("sub_category", sa.String(length=120), nullable=True),
        sa.Column("crime_additional_info", sa.Text(), nullable=False),
        sa.Column("complainant_alias", sa.String(length=80), nullable=True),
        sa.Column("amount_lost", sa.Float(), nullable=True),
        sa.Column("incident_date", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("raw_row", sa.JSON(), nullable=True),
        sa.Column("batch_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["upload_batches.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("complaint_ref"),
    )
    op.create_index("ix_complaints_complaint_ref", "complaints", ["complaint_ref"])
    op.create_index("ix_complaints_district", "complaints", ["district"])
    op.create_index("ix_complaints_status", "complaints", ["status"])

    op.create_table(
        "indicators",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("complaint_id", sa.Integer(), nullable=False),
        sa.Column("indicator_type", sa.String(length=32), nullable=False),
        sa.Column("value", sa.String(length=512), nullable=False),
        sa.Column("normalized_value", sa.String(length=512), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("status_label", sa.String(length=32), nullable=False),
        sa.Column("context_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_indicators_complaint_id", "indicators", ["complaint_id"])
    op.create_index("ix_indicators_indicator_type", "indicators", ["indicator_type"])
    op.create_index("ix_indicators_normalized_value", "indicators", ["normalized_value"])

    op.create_table(
        "campaigns",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("cluster_score", sa.Float(), nullable=False),
        sa.Column("indicator_count", sa.Integer(), nullable=False),
        sa.Column("complaint_count", sa.Integer(), nullable=False),
        sa.Column("shared_attributes", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    op.create_table(
        "correlation_edges",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source_node_id", sa.String(length=128), nullable=False),
        sa.Column("target_node_id", sa.String(length=128), nullable=False),
        sa.Column("edge_type", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("campaign_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_correlation_edges_source_node_id", "correlation_edges", ["source_node_id"])
    op.create_index("ix_correlation_edges_target_node_id", "correlation_edges", ["target_node_id"])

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
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["indicator_id"], ["indicators.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scan_results_complaint_id", "scan_results", ["complaint_id"])

    op.create_table(
        "domain_intel",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=False),
        sa.Column("registrar", sa.String(length=160), nullable=True),
        sa.Column("created_date", sa.String(length=32), nullable=True),
        sa.Column("expiry_date", sa.String(length=32), nullable=True),
        sa.Column("domain_age_days", sa.Integer(), nullable=True),
        sa.Column("dns_records", sa.JSON(), nullable=True),
        sa.Column("nameservers", sa.JSON(), nullable=True),
        sa.Column("mx_records", sa.JSON(), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("asn", sa.String(length=64), nullable=True),
        sa.Column("hosting_provider", sa.String(length=160), nullable=True),
        sa.Column("ssl_issuer", sa.String(length=160), nullable=True),
        sa.Column("ssl_valid_from", sa.String(length=32), nullable=True),
        sa.Column("ssl_valid_to", sa.String(length=32), nullable=True),
        sa.Column("ssl_valid", sa.Boolean(), nullable=False),
        sa.Column("blacklist_matches", sa.JSON(), nullable=True),
        sa.Column("lookup_mode", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("domain"),
    )
    op.create_index("ix_domain_intel_domain", "domain_intel", ["domain"])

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
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scan_id"], ["scan_results.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_payment_intel_complaint_id", "payment_intel", ["complaint_id"])

    op.create_table(
        "risk_assessments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("complaint_id", sa.Integer(), nullable=False),
        sa.Column("score_percentage", sa.Float(), nullable=False),
        sa.Column("risk_level", sa.String(length=24), nullable=False),
        sa.Column("applicable_weight", sa.Float(), nullable=False),
        sa.Column("triggered_weight", sa.Float(), nullable=False),
        sa.Column("triggered_rules", sa.JSON(), nullable=True),
        sa.Column("ai_website_type", sa.String(length=120), nullable=False),
        sa.Column("ai_confidence", sa.Float(), nullable=False),
        sa.Column("ai_reasoning", sa.JSON(), nullable=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("complaint_id"),
    )
    op.create_index("ix_risk_assessments_complaint_id", "risk_assessments", ["complaint_id"])

    op.create_table(
        "verifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("complaint_id", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("final_category", sa.String(length=120), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("verified_by", sa.String(length=80), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("complaint_id"),
    )
    op.create_index("ix_verifications_complaint_id", "verifications", ["complaint_id"])

    op.create_table(
        "evidence_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("complaint_id", sa.Integer(), nullable=True),
        sa.Column("artifact_type", sa.String(length=40), nullable=False),
        sa.Column("file_path", sa.String(length=512), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_evidence_records_complaint_id", "evidence_records", ["complaint_id"])

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("actor", sa.String(length=80), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_log_action", "audit_log", ["action"])


def downgrade() -> None:
    op.drop_index("ix_audit_log_action", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_index("ix_evidence_records_complaint_id", table_name="evidence_records")
    op.drop_table("evidence_records")
    op.drop_index("ix_verifications_complaint_id", table_name="verifications")
    op.drop_table("verifications")
    op.drop_index("ix_risk_assessments_complaint_id", table_name="risk_assessments")
    op.drop_table("risk_assessments")
    op.drop_index("ix_payment_intel_complaint_id", table_name="payment_intel")
    op.drop_table("payment_intel")
    op.drop_index("ix_domain_intel_domain", table_name="domain_intel")
    op.drop_table("domain_intel")
    op.drop_index("ix_scan_results_complaint_id", table_name="scan_results")
    op.drop_table("scan_results")
    op.drop_index("ix_correlation_edges_target_node_id", table_name="correlation_edges")
    op.drop_index("ix_correlation_edges_source_node_id", table_name="correlation_edges")
    op.drop_table("correlation_edges")
    op.drop_table("campaigns")
    op.drop_index("ix_indicators_normalized_value", table_name="indicators")
    op.drop_index("ix_indicators_indicator_type", table_name="indicators")
    op.drop_index("ix_indicators_complaint_id", table_name="indicators")
    op.drop_table("indicators")
    op.drop_index("ix_complaints_status", table_name="complaints")
    op.drop_index("ix_complaints_district", table_name="complaints")
    op.drop_index("ix_complaints_complaint_ref", table_name="complaints")
    op.drop_table("complaints")
    op.drop_table("upload_batches")
