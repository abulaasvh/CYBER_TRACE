"""Pydantic schemas for Module 5: Domain intelligence, blacklist, payment red flags, and infrastructure correlation."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class DomainHistoryEntry(BaseModel):
    date: str
    ip_address: Optional[str] = None
    nameservers: list[str] = Field(default_factory=list)
    note: str


class DomainIntelResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    domain: str
    registrar: Optional[str] = None
    created_date: Optional[str] = None
    expiry_date: Optional[str] = None
    domain_age_days: Optional[int] = None
    is_newly_registered: bool = False
    status: Optional[str] = None
    abuse_email: Optional[str] = None
    legal_email: Optional[str] = None
    dns_records: dict[str, Any] = Field(default_factory=dict)
    nameservers: list[str] = Field(default_factory=list)
    mx_records: list[str] = Field(default_factory=list)
    txt_records: list[str] = Field(default_factory=list)
    aaaa_records: list[str] = Field(default_factory=list)
    ip_address: Optional[str] = None
    asn: Optional[str] = None
    hosting_provider: Optional[str] = None
    cdn_proxy: bool = False
    privacy_protected: bool = False
    ssl_issuer: Optional[str] = None
    ssl_valid_from: Optional[str] = None
    ssl_valid_to: Optional[str] = None
    ssl_valid: bool = False
    ssl_serial: Optional[str] = None
    ssl_fingerprint: Optional[str] = None
    history: list[DomainHistoryEntry] = Field(default_factory=list)
    source: str
    is_simulated: bool
    simulated_label: Optional[str] = None
    lookup_mode: str
    retrieved_at: datetime
    recommendation_notice: str = "Automated intelligence indicator — requires verification."


class DomainHistoryResponse(BaseModel):
    domain: str
    is_simulated: bool
    simulated_label: Optional[str] = None
    history: list[DomainHistoryEntry] = Field(default_factory=list)


class BlacklistSourceMatch(BaseModel):
    source_id: str
    source_name: str
    source_type: str
    reliability: str
    matched_status: str  # Confirmed Blacklisted | Reported | Suspected | Not Found | Unknown
    reason: Optional[str] = None


class BlacklistStatusResponse(BaseModel):
    domain: str
    status: str  # Confirmed Blacklisted | Reported | Suspected | Not Found | Unknown
    source: str
    date: Optional[str] = None
    category_or_reason: str
    reliability: str
    previous_internal_complaint_count: int = 0
    previous_action: Optional[str] = None
    related_blacklisted_domains: list[str] = Field(default_factory=list)
    source_checks: list[BlacklistSourceMatch] = Field(default_factory=list)
    indicator_notice: str = "Intelligence indicator — not a final decision."


class PaymentRedFlagResult(BaseModel):
    id: str
    name: str
    description: str
    weight: float
    applicable: bool
    triggered: bool
    reason: str


class PaymentIntelResponse(BaseModel):
    scan_id: int
    domain: Optional[str] = None
    payment_modes: list[str] = Field(default_factory=list)
    gateway_identified: Optional[str] = None
    gateway_domain: Optional[str] = None
    upi_ids: list[str] = Field(default_factory=list)
    beneficiaries: list[str] = Field(default_factory=list)
    beneficiary_visible: bool = False
    qr_beneficiary_visible: bool = False
    anonymous_payment_indicator: bool = False
    suspicious_payment_indicator: bool = False
    illegal_gateway_indicator: str = "Requires Verification"
    number_of_red_flags: int = 0
    applicable_weight: float = 0.0
    triggered_weight: float = 0.0
    payment_risk_percentage: float = 0.0
    red_flags: list[PaymentRedFlagResult] = Field(default_factory=list)
    explanation: str
    verification_status: str = "Pending"
    recommendation_notice: str = "AI-assisted payment recommendation — requires human verification."


class InfrastructureClusterOut(BaseModel):
    id: int
    name: str
    cluster_kind: str
    summary: str
    cluster_score: float
    domains: list[str] = Field(default_factory=list)
    complaint_count: int = 0
    districts: list[str] = Field(default_factory=list)
    shared_reasons: list[str] = Field(default_factory=list)


class InfrastructureClustersResponse(BaseModel):
    clusters: list[InfrastructureClusterOut]
    total_clusters: int
    edge_count: int
    additional_domains_linked: int
    additional_complaints_linked: int
    stoplisted_cdn_skips: list[str] = Field(default_factory=list)
