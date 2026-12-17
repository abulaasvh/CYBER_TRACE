"""Pydantic schemas for complaint ingestion and listing."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class ComplaintPreviewRow(BaseModel):
    complaint_ref: str
    district: str
    category_reported: str
    sub_category: Optional[str] = None
    crime_additional_info: str
    complainant_alias: Optional[str] = None
    amount_lost: Optional[float] = None
    incident_date: Optional[str] = None


class UploadPreviewResponse(BaseModel):
    filename: str
    file_type: str
    total_rows: int
    detected_columns: list[str]
    missing_required_columns: list[str]
    validation_errors: list[str]
    is_valid: bool
    preview_rows: list[ComplaintPreviewRow]


class UploadCommitResponse(BaseModel):
    batch_id: int
    filename: str
    file_type: str
    total_rows: int
    inserted_count: int
    skipped_duplicates: int
    errors: list[str]


class IndicatorSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    indicator_type: str
    value: str
    normalized_value: str
    source: str
    sources: Optional[list[str]] = None
    offsets: Optional[list[dict[str, int]]] = None
    confidence: float
    status_label: str
    context_note: Optional[str] = None


class ComplaintListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_ref: str
    district: str
    category_reported: str
    sub_category: Optional[str] = None
    crime_additional_info: str
    complainant_alias: Optional[str] = None
    amount_lost: Optional[float] = None
    incident_date: Optional[str] = None
    status: str
    extraction_mode: Optional[str] = None
    batch_id: Optional[int] = None
    created_at: datetime
    indicator_count: int = 0


class ComplaintDetailResponse(ComplaintListItem):
    raw_row: Optional[dict[str, Any]] = None
    indicators: list[IndicatorSummary] = Field(default_factory=list)


class ComplaintListResponse(BaseModel):
    items: list[ComplaintListItem]
    total: int
    districts: list[str]
    statuses: list[str]
