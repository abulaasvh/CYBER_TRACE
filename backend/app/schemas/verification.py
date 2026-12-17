"""Pydantic schemas for Module 7 human verification workflow."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

VerificationDecision = Literal[
    "Pending",
    "Confirmed",
    "Rejected",
    "Modified",
    "Needs Examination",
    "False Positive",
]

VerificationAction = Literal[
    "Confirmed",
    "Rejected",
    "Modified",
    "Needs Examination",
    "False Positive",
    "ApproveNotice",
]


class VerifyAssessmentRequest(BaseModel):
    decision: VerificationAction
    final_category: Optional[str] = None
    remarks: str = ""
    evidence_refs: list[str] = Field(default_factory=list)


class VerifyFlagsRequest(BaseModel):
    confirmed_flag_ids: list[str] = Field(default_factory=list)
    dismissed_flag_ids: list[str] = Field(default_factory=list)
    remarks: str = ""


class VerificationStateOut(BaseModel):
    assessment_id: int
    complaint_id: Optional[int] = None
    domain: Optional[str] = None
    decision: str
    final_category: Optional[str] = None
    remarks: Optional[str] = None
    confirmed_flag_ids: list[str] = Field(default_factory=list)
    dismissed_flag_ids: list[str] = Field(default_factory=list)
    ai_risk_percentage: float
    ai_risk_level: str
    ai_website_type: str
    ai_confidence: float
    verified_risk_percentage: Optional[float] = None
    verified_risk_level: Optional[str] = None
    evidence_refs: list[str] = Field(default_factory=list)
    supervisor_approved: bool = False
    supervisor_approved_by: Optional[str] = None
    supervisor_approved_at: Optional[datetime] = None
    verified_by: Optional[str] = None
    verified_at: Optional[datetime] = None


class VerificationHistoryItem(BaseModel):
    id: int
    assessment_id: int
    actor: str
    actor_role: str
    action: str
    previous_state: Optional[dict] = None
    new_state: Optional[dict] = None
    remarks: Optional[str] = None
    created_at: datetime


class VerificationQueueItem(BaseModel):
    assessment_id: int
    scan_id: Optional[int] = None
    complaint_id: Optional[int] = None
    complaint_ref: Optional[str] = None
    district: Optional[str] = None
    domain: Optional[str] = None
    url: Optional[str] = None
    ai_website_type: str
    ai_confidence: float
    ai_risk_percentage: float
    ai_risk_level: str
    recommended_action: str
    verification_status: str
    final_category: Optional[str] = None
    verified_risk_percentage: Optional[float] = None
    verified_risk_level: Optional[str] = None
    supervisor_approved: bool = False
    red_flag_count: int = 0
    has_screenshot: bool = False
    computed_at: datetime
