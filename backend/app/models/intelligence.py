"""Correlation, campaign, website scan, domain intel, and payment intel models."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class KnownDomain(Base):
    """Local threat intelligence domain status catalog."""

    __tablename__ = "known_domains"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(40), index=True, nullable=False, default="New")
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    reported_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    reliability: Mapped[str] = mapped_column(String(24), nullable=False, default="high")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Campaign(Base):
    """Cluster of correlated complaints/indicators sharing infrastructure or patterns."""

    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    cluster_kind: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="complaint_campaign")
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    cluster_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    indicator_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    complaint_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    districts: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    member_complaint_ids: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    shared_indicators: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    shared_attributes: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CorrelationEdge(Base):
    """Explainable graph link between two investigative entities."""

    __tablename__ = "correlation_edges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_node_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    target_node_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    edge_type: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.8)
    campaign_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class WebsiteScan(Base):
    """Passive Playwright website scan output stored in website_scans with SHA-256 integrity."""

    __tablename__ = "website_scans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("complaints.id", ondelete="SET NULL"), index=True, nullable=True
    )
    indicator_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("indicators.id", ondelete="SET NULL"), nullable=True
    )
    original_url: Mapped[str] = mapped_column(String(512), nullable=False)
    final_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    protocol: Mapped[str] = mapped_column(String(16), nullable=False, default="http")
    redirect_chain: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    page_title: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    visible_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    meta_tags: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    html_snapshot_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    html_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    screenshot_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    screenshot_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    login_elements: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    registration_elements: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    payment_elements: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    contact_info: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    suspicious_claims: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    failure_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class DomainIntel(Base):
    """Domain, DNS, SSL, hosting, history, and blacklist intelligence record."""

    __tablename__ = "domain_intel"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    registrar: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    created_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    expiry_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    domain_age_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    abuse_email: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    legal_email: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    dns_records: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    nameservers: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    mx_records: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    txt_records: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    aaaa_records: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    asn: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    hosting_provider: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    cdn_proxy: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    privacy_protected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ssl_issuer: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    ssl_valid_from: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    ssl_valid_to: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    ssl_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ssl_serial: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    ssl_fingerprint: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    history: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    blacklist_matches: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    source: Mapped[str] = mapped_column(String(160), nullable=False, default="Simulated Fixture")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    lookup_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="fixture")
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class PaymentIntel(Base):
    """Passively detected payment modes, gateway cues, 16 red flags, and weighted risk."""

    __tablename__ = "payment_intel"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("complaints.id", ondelete="SET NULL"), index=True, nullable=True
    )
    scan_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("website_scans.id", ondelete="CASCADE"), unique=True, index=True, nullable=True
    )
    payment_modes: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    gateway_detected: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    gateway_domain: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    upi_ids: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    beneficiaries: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    beneficiary_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    qr_beneficiary_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    anonymous_payment_indicator: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    suspicious_payment_indicator: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    illegal_gateway_indicator: Mapped[str] = mapped_column(
        String(32), nullable=False, default="Requires Verification"
    )
    red_flags: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    red_flag_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    applicable_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    triggered_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    payment_risk_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="Pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
