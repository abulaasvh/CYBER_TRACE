"""Pydantic schemas for indicator extraction and analysis endpoints."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


IndicatorType = Literal[
    "url",
    "domain",
    "email",
    "phone",
    "upi",
    "telegram",
    "whatsapp",
    "instagram",
    "facebook",
    "payment_link",
    "crypto_wallet",
    "qr_mention",
]

SourceLayer = Literal["regex", "nlp", "llm"]


class OffsetSpan(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class IndicatorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_id: int
    complaint_ref: Optional[str] = None
    indicator_type: str
    value: str
    normalized_value: str
    source: str
    sources: list[str] = Field(default_factory=list)
    offsets: list[OffsetSpan] = Field(default_factory=list)
    confidence: float
    status_label: str
    context_note: Optional[str] = None
    created_at: datetime


class IndicatorListResponse(BaseModel):
    items: list[IndicatorOut]
    total: int
    counts_by_type: dict[str, int]


class ComplaintIndicatorsResponse(BaseModel):
    complaint_id: int
    complaint_ref: str
    extraction_mode: Optional[str] = None
    fallback_used: bool = False
    indicators: list[IndicatorOut]
    counts_by_type: dict[str, int]


class AnalyzeRequest(BaseModel):
    complaint_ids: list[int] = Field(
        default_factory=list,
        description="Complaint IDs to analyze. If empty and analyze_all=true, analyzes all complaints.",
    )
    analyze_all: bool = False
    use_llm: bool = True


class AnalyzeComplaintResult(BaseModel):
    complaint_id: int
    complaint_ref: str
    indicator_count: int
    extraction_mode: str
    fallback_used: bool
    fallback_reason: Optional[str] = None
    per_type_counts: dict[str, int] = Field(default_factory=dict)


class AnalyzeResponse(BaseModel):
    job_id: str
    status: Literal["completed", "completed_with_fallback"]
    analyzed_count: int
    total_indicators: int
    fallback_used: bool
    fallback_reason: Optional[str] = None
    per_type_counts: dict[str, int] = Field(default_factory=dict)
    results: list[AnalyzeComplaintResult] = Field(default_factory=list)


class OllamaIndicatorItem(BaseModel):
    """Strict JSON schema expected from Ollama local LLM."""

    indicator_type: IndicatorType
    raw_value: str = Field(min_length=2, max_length=512)
    confidence: float = Field(ge=0.0, le=1.0, default=0.8)
    context_note: Optional[str] = Field(default=None, max_length=240)


class OllamaExtractionOutput(BaseModel):
    """Root JSON object returned by Ollama."""

    indicators: list[OllamaIndicatorItem] = Field(default_factory=list)
    language_notes: Optional[str] = None
