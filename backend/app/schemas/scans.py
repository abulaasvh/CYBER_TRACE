"""Pydantic schemas for Module 4 passive website investigation and integrity verification."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class ScanRequest(BaseModel):
    complaint_ids: list[int] = Field(default_factory=list)
    indicator_ids: list[int] = Field(default_factory=list)
    urls: list[str] = Field(default_factory=list)
    scan_all_selected_indicators: bool = False


class WebsiteScanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_id: Optional[int] = None
    complaint_ref: Optional[str] = None
    indicator_id: Optional[int] = None
    original_url: str
    final_url: Optional[str] = None
    protocol: str
    redirect_chain: list[dict[str, Any]] = Field(default_factory=list)
    http_status: Optional[int] = None
    scanned_at: datetime
    page_title: Optional[str] = None
    visible_text: Optional[str] = None
    meta_tags: dict[str, str] = Field(default_factory=dict)
    screenshot_path: Optional[str] = None
    screenshot_sha256: Optional[str] = None
    html_snapshot_path: Optional[str] = None
    html_sha256: Optional[str] = None
    login_elements: dict[str, Any] = Field(default_factory=dict)
    registration_elements: dict[str, Any] = Field(default_factory=dict)
    payment_elements: dict[str, Any] = Field(default_factory=dict)
    contact_info: dict[str, Any] = Field(default_factory=dict)
    suspicious_claims: list[dict[str, Any]] = Field(default_factory=list)
    failure_reason: Optional[str] = None
    failure_detail: Optional[str] = None
    has_screenshot: bool = False
    observation_notice: str = "Automated observation, requires verification"


class ScanBatchResponse(BaseModel):
    scanned_count: int
    succeeded_count: int
    failed_count: int
    scans: list[WebsiteScanOut]


class ScanListResponse(BaseModel):
    items: list[WebsiteScanOut]
    total: int


class IntegrityArtifactCheck(BaseModel):
    artifact_type: str
    file_path: Optional[str] = None
    expected_sha256: Optional[str] = None
    actual_sha256: Optional[str] = None
    status: str  # "match" | "mismatch" | "missing" | "not_applicable"


class VerifyIntegrityResponse(BaseModel):
    scan_id: int
    overall_status: str  # "verified" | "mismatch" | "missing" | "no_artifacts"
    checked_at: datetime
    artifacts: list[IntegrityArtifactCheck]
