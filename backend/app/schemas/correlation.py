"""Pydantic schemas for correlation graph, campaigns, domain status, and look-alike detection."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class DomainStatusResponse(BaseModel):
    domain: str
    status: str
    source: str
    reported_date: Optional[str] = None
    reason: str
    reliability: str
    complaint_count: int = 0
    districts: list[str] = Field(default_factory=list)


class LookalikeMatch(BaseModel):
    suspect_domain: str
    target_domain: str
    target_source: str  # "protected_brand" | "known_domain"
    brand_or_status: str
    techniques: list[str]
    similarity_score: float
    edit_distance: int
    reason: str
    complaint_count: int = 0


class LookalikeListResponse(BaseModel):
    items: list[LookalikeMatch]
    total: int


class GraphNode(BaseModel):
    id: str
    node_type: str  # complaint | domain | url | ip | phone | email | handle | payment_id
    label: str
    status: Optional[str] = None
    district: Optional[str] = None
    campaign_id: Optional[int] = None
    complaint_id: Optional[int] = None
    complaint_count: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    relation_type: str
    weight: float
    confidence: float
    reason: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    campaign_id: Optional[int] = None


class GraphResponse(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    total_nodes: int
    total_edges: int
    disclaimer: str = (
        "Possible investigative relationship — requires human verification. Graph links never imply guilt."
    )


class CampaignSharedIndicator(BaseModel):
    indicator_type: str
    normalized_value: str
    complaint_count: int
    districts: list[str] = Field(default_factory=list)


class CampaignOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    summary: str
    cluster_score: float
    indicator_count: int
    complaint_count: int
    districts: list[str] = Field(default_factory=list)
    member_complaint_ids: list[int] = Field(default_factory=list)
    member_complaint_refs: list[str] = Field(default_factory=list)
    shared_indicators: list[CampaignSharedIndicator] = Field(default_factory=list)
    created_at: datetime


class CampaignListResponse(BaseModel):
    items: list[CampaignOut]
    total: int


class CorrelateResponse(BaseModel):
    status: str
    edge_count: int
    campaign_count: int
    lookalike_count: int
    campaigns: list[CampaignOut] = Field(default_factory=list)


class RelatedComplaintItem(BaseModel):
    complaint_id: int
    complaint_ref: str
    district: str
    category_reported: str
    status: str
    relation_reasons: list[str]
    shared_values: list[str]
    confidence: float
    campaign_id: Optional[int] = None
    campaign_name: Optional[str] = None


class RelatedComplaintsResponse(BaseModel):
    complaint_id: int
    complaint_ref: str
    campaign_id: Optional[int] = None
    campaign_name: Optional[str] = None
    related: list[RelatedComplaintItem]
