"""Add verification history, hash chain on evidence_records, and draft_notices table.

Revision ID: 007_verification_evidence_notices
Revises: 006_risk_assessments_v2
Create Date: 2026-12-14
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "007_verification_evidence_notices"
down_revision: Union[str, None] = "006_risk_assessments_v2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_verifications_complaint_id", table_name="verifications")
    op.drop_table("verifications")

    op.create_table(
        "verifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("assessment_id", sa.Integer(), nullable=True),
        sa.Column("complaint_id", sa.Integer(), nullable=True),
        sa.Column("decision", sa.String(length=32), nullable=False, server_default="Pending"),
        sa.Column("final_category", sa.String(length=120), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("confirmed_flag_ids", sa.JSON(), nullable=True),
        sa.Column("dismissed_flag_ids", sa.JSON(), nullable=True),
        sa.Column("verified_risk_percentage", sa.Float(), nullable=True),
        sa.Column("verified_risk_level", sa.String(length=24), nullable=True),
        sa.Column("evidence_refs", sa.JSON(), nullable=True),
        sa.Column("supervisor_approved", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("supervisor_approved_by", sa.String(length=80), nullable=True),
        sa.Column("supervisor_approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_by", sa.String(length=80), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["assessment_id"], ["risk_assessments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("assessment_id"),
    )
    op.create_index("ix_verifications_assessment_id", "verifications", ["assessment_id"])
    op.create_index("ix_verifications_complaint_id", "verifications", ["complaint_id"])

    op.create_table(
        "verification_history",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("assessment_id", sa.Integer(), nullable=False),
        sa.Column("actor", sa.String(length=80), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("previous_state", sa.JSON(), nullable=True),
        sa.Column("new_state", sa.JSON(), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["assessment_id"], ["risk_assessments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_verification_history_assessment_id", "verification_history", ["assessment_id"])

    op.add_column("evidence_records", sa.Column("scan_id", sa.Integer(), nullable=True))
    op.add_column("evidence_records", sa.Column("prev_hash", sa.String(length=64), nullable=True))
    op.add_column("evidence_records", sa.Column("chain_hash", sa.String(length=64), nullable=True))
    op.add_column("evidence_records", sa.Column("source_ref", sa.String(length=255), nullable=True))
    op.create_index("ix_evidence_records_scan_id", "evidence_records", ["scan_id"])

    op.create_table(
        "draft_notices",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("assessment_id", sa.Integer(), nullable=False),
        sa.Column("complaint_id", sa.Integer(), nullable=True),
        sa.Column("domain", sa.String(length=255), nullable=True),
        sa.Column("verified_category", sa.String(length=120), nullable=False),
        sa.Column("intermediary", sa.String(length=255), nullable=False),
        sa.Column("format", sa.String(length=16), nullable=False),
        sa.Column("file_path", sa.String(length=512), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("evidence_sha256", sa.String(length=64), nullable=True),
        sa.Column("confirmed_flags_json", sa.JSON(), nullable=True),
        sa.Column("generated_by", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["assessment_id"], ["risk_assessments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_draft_notices_assessment_id", "draft_notices", ["assessment_id"])


def downgrade() -> None:
    op.drop_index("ix_draft_notices_assessment_id", table_name="draft_notices")
    op.drop_table("draft_notices")
    op.drop_index("ix_evidence_records_scan_id", table_name="evidence_records")
    op.drop_column("evidence_records", "source_ref")
    op.drop_column("evidence_records", "chain_hash")
    op.drop_column("evidence_records", "prev_hash")
    op.drop_column("evidence_records", "scan_id")
    op.drop_index("ix_verification_history_assessment_id", table_name="verification_history")
    op.drop_table("verification_history")
    op.drop_index("ix_verifications_complaint_id", table_name="verifications")
    op.drop_index("ix_verifications_assessment_id", table_name="verifications")
    op.drop_table("verifications")
    op.create_table(
        "verifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("complaint_id", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("final_category", sa.String(length=120), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("verified_by", sa.String(length=80), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("complaint_id"),
    )
    op.create_index("ix_verifications_complaint_id", "verifications", ["complaint_id"])
