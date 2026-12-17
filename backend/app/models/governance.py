"""Risk scoring, human verification, evidence vault, and audit log models."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RiskAssessment(Base):
    """Explainable weighted risk score, dual website classification, and recommended action."""

    __tablename__ = "risk_assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scan_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("website_scans.id", ondelete="CASCADE"), unique=True, index=True, nullable=True
    )
    complaint_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("complaints.id", ondelete="SET NULL"), index=True, nullable=True
    )
    domain: Mapped[Optional[str]] = mapped_column(String(255), index=True, nullable=True)
    red_flag_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    applicable_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    score_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    risk_level: Mapped[str] = mapped_column(String(24), nullable=False, default="Low")
    applicable_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    triggered_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    triggered_rules: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    rule_based_type: Mapped[str] = mapped_column(String(120), nullable=False, default="Suspicious / Undetermined")
    rule_based_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    llm_type: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    llm_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    llm_explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    llm_evidence_quotes: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    classifier_agreement: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    llm_fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    llm_fallback_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ai_website_type: Mapped[str] = mapped_column(String(120), nullable=False, default="Unclassified")
    ai_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    ai_reasoning: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    recommended_action: Mapped[str] = mapped_column(String(32), nullable=False, default="Monitor")
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="Pending")
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Verification(Base):
    """Mandatory human verification decision stored separately from AI recommendation."""

    __tablename__ = "verifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    assessment_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("risk_assessments.id", ondelete="CASCADE"), unique=True, index=True, nullable=True
    )
    complaint_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("complaints.id", ondelete="SET NULL"), index=True, nullable=True
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False, default="Pending")
    final_category: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confirmed_flag_ids: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    dismissed_flag_ids: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    verified_risk_percentage: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    verified_risk_level: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    evidence_refs: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    supervisor_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    supervisor_approved_by: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    supervisor_approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by: Mapped[str] = mapped_column(String(80), nullable=False)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class VerificationHistory(Base):
    """Append-only history of every verification and per-flag change."""

    __tablename__ = "verification_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("risk_assessments.id", ondelete="CASCADE"), index=True, nullable=False
    )
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_state: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    new_state: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class EvidenceRecord(Base):
    """Local evidence vault artifact indexed with SHA-256 and tamper-evident hash chain."""

    __tablename__ = "evidence_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("complaints.id", ondelete="CASCADE"), index=True, nullable=True
    )
    scan_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("website_scans.id", ondelete="SET NULL"), index=True, nullable=True
    )
    artifact_type: Mapped[str] = mapped_column(String(40), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    prev_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    chain_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class DraftNotice(Base):
    """Generated draft Section 79(3)(b) notice (PDF/DOCX) stored with SHA-256."""

    __tablename__ = "draft_notices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("risk_assessments.id", ondelete="CASCADE"), index=True, nullable=False
    )
    complaint_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("complaints.id", ondelete="SET NULL"), nullable=True
    )
    domain: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    verified_category: Mapped[str] = mapped_column(String(120), nullable=False)
    intermediary: Mapped[str] = mapped_column(String(255), nullable=False)
    format: Mapped[str] = mapped_column(String(16), nullable=False, default="pdf")
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    confirmed_flags_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    generated_by: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class AuditLog(Base):
    """Immutable audit log recording every investigator and system action."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False, default="analyst")
    action: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    details: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
