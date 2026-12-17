"""Upgrade risk_assessments to link to website_scans with dual classification and recommended actions.

Revision ID: 006_risk_assessments_v2
Revises: 005_domain_payment_infra
Create Date: 2026-12-14
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "006_risk_assessments_v2"
down_revision: Union[str, None] = "005_domain_payment_infra"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_risk_assessments_complaint_id", table_name="risk_assessments")
    op.drop_table("risk_assessments")

    op.create_table(
        "risk_assessments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("scan_id", sa.Integer(), nullable=True),
        sa.Column("complaint_id", sa.Integer(), nullable=True),
        sa.Column("domain", sa.String(length=255), nullable=True),
        sa.Column("red_flag_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("applicable_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("score_percentage", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("risk_level", sa.String(length=24), nullable=False, server_default="Low"),
        sa.Column("applicable_weight", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("triggered_weight", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("triggered_rules", sa.JSON(), nullable=True),
        sa.Column("rule_based_type", sa.String(length=120), nullable=False, server_default="Suspicious / Undetermined"),
        sa.Column("rule_based_confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("llm_type", sa.String(length=120), nullable=True),
        sa.Column("llm_confidence", sa.Float(), nullable=True),
        sa.Column("llm_explanation", sa.Text(), nullable=True),
        sa.Column("llm_evidence_quotes", sa.JSON(), nullable=True),
        sa.Column("classifier_agreement", sa.String(length=32), nullable=True),
        sa.Column("llm_fallback_used", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("llm_fallback_reason", sa.Text(), nullable=True),
        sa.Column("ai_website_type", sa.String(length=120), nullable=False, server_default="Unclassified"),
        sa.Column("ai_confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("ai_reasoning", sa.JSON(), nullable=True),
        sa.Column("recommended_action", sa.String(length=32), nullable=False, server_default="Monitor"),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="Pending"),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["scan_id"], ["website_scans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scan_id"),
    )
    op.create_index("ix_risk_assessments_scan_id", "risk_assessments", ["scan_id"])
    op.create_index("ix_risk_assessments_complaint_id", "risk_assessments", ["complaint_id"])
    op.create_index("ix_risk_assessments_domain", "risk_assessments", ["domain"])


def downgrade() -> None:
    op.drop_index("ix_risk_assessments_domain", table_name="risk_assessments")
    op.drop_index("ix_risk_assessments_complaint_id", table_name="risk_assessments")
    op.drop_index("ix_risk_assessments_scan_id", table_name="risk_assessments")
    op.drop_table("risk_assessments")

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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("complaint_id"),
    )
    op.create_index("ix_risk_assessments_complaint_id", "risk_assessments", ["complaint_id"])
