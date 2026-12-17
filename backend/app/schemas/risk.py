"""Pydantic schemas for Module 6: Risk engine, dual website classifier, consolidated records, and rules config."""

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class RiskRuleConfigItem(BaseModel):
    id: str = Field(min_length=2, max_length=120)
    category: Literal["domain_infrastructure", "content", "payment", "correlation"]
    description: str = Field(min_length=2, max_length=400)
    weight: float = Field(gt=0, le=100)
    condition: str = Field(min_length=1, max_length=300)
    applicable_when: str = Field(default="True", max_length=300)


class RiskThresholdsConfig(BaseModel):
    low_max: float = Field(ge=0, le=100)
    medium_max: float = Field(ge=0, le=100)
    high_max: float = Field(ge=0, le=100)
    critical_min: float = Field(ge=0, le=100)


class RiskRulesConfigPayload(BaseModel):
    version: str = "1.0"
    thresholds: RiskThresholdsConfig
    rules: list[RiskRuleConfigItem]


class EvaluatedRiskRule(BaseModel):
    id: str
    category: str
    description: str
    weight: float
    applicable: bool
    triggered: bool
    reason: str
    evidence_ref: Optional[str] = None


class OllamaClassifierOutput(BaseModel):
    """Strict JSON schema expected from local Ollama website classifier."""

    website_type: str = Field(min_length=2, max_length=120)
    confidence: float = Field(ge=0.0, le=1.0)
    explanation: str = Field(min_length=2, max_length=600)
    evidence_quotes: list[str] = Field(default_factory=list)


class RiskAssessmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    scan_id: Optional[int] = None
    complaint_id: Optional[int] = None
    domain: Optional[str] = None
    url: Optional[str] = None
    final_url: Optional[str] = None
    number_of_red_flags: int
    number_of_applicable_criteria: int
    weighted_score: float
    applicable_weight: float
    red_flag_percentage: float
    risk_level: str
    rules: list[EvaluatedRiskRule] = Field(default_factory=list)
    rule_based_type: str
    rule_based_confidence: float
    llm_type: Optional[str] = None
    llm_confidence: Optional[float] = None
    llm_explanation: Optional[str] = None
    llm_evidence_quotes: list[str] = Field(default_factory=list)
    classifier_agreement: Optional[str] = None
    llm_fallback_used: bool = True
    llm_fallback_reason: Optional[str] = None
    ai_website_type: str
    ai_confidence: float
    ai_reasoning: list[str] = Field(default_factory=list)
    recommended_action: str
    action_notice: str = "Recommendation only — human verification mandatory before final action."
    verification_status: str = "Pending"
    computed_at: datetime


class AssessmentListResponse(BaseModel):
    items: list[RiskAssessmentOut]
    total: int


class ConsolidatedRecordRow(BaseModel):
    """Section C consolidated investigative record row."""

    assessment_id: int
    scan_id: Optional[int] = None
    complaint_id: Optional[int] = None
    complaint_ref: Optional[str] = None
    url: str
    final_url: Optional[str] = None
    domain: Optional[str] = None
    website_type: str
    fraud_type: Optional[str] = None
    blacklist_status: str
    blacklist_source: Optional[str] = None
    domain_age_days: Optional[int] = None
    hosting_ip: Optional[str] = None
    payment_mode: list[str] = Field(default_factory=list)
    payment_gateway: Optional[str] = None
    anonymous_transfer: bool = False
    suspicious_payment: bool = False
    payment_red_flags: int = 0
    website_red_flags: int = 0
    red_flag_percentage: float
    risk_level: str
    ai_confidence: float
    evidence_available: list[str] = Field(default_factory=list)
    human_verification: str = "Pending"
    reviewer_remarks: Optional[str] = None
    action_recommended: str
    evidence_timestamp: datetime


class ConsolidatedRecordsResponse(BaseModel):
    items: list[ConsolidatedRecordRow]
    total: int
