"""API endpoints for intelligence correlation, graph, campaigns, domain status, and look-alikes."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext, get_actor
from app.core.database import get_db
from app.models.intelligence import Campaign
from app.schemas.correlation import (
    CampaignListResponse,
    CampaignOut,
    CampaignSharedIndicator,
    CorrelateResponse,
    DomainStatusResponse,
    GraphResponse,
    LookalikeListResponse,
    RelatedComplaintsResponse,
)
from app.services.correlation import (
    compute_lookalikes,
    get_graph_view,
    get_related_complaints,
    lookup_domain_status,
    rebuild_correlations,
)

router = APIRouter(tags=["Correlation"])


def _to_campaign_out(camp: Campaign) -> CampaignOut:
    attrs = camp.shared_attributes or {}
    refs = attrs.get("member_complaint_refs", [])
    shared_raw = camp.shared_indicators or []
    shared = [CampaignSharedIndicator(**s) for s in shared_raw if isinstance(s, dict)]
    return CampaignOut(
        id=camp.id,
        name=camp.name,
        summary=camp.summary,
        cluster_score=camp.cluster_score,
        indicator_count=camp.indicator_count,
        complaint_count=camp.complaint_count,
        districts=list(camp.districts or []),
        member_complaint_ids=list(camp.member_complaint_ids or []),
        member_complaint_refs=list(refs),
        shared_indicators=shared,
        created_at=camp.created_at,
    )


@router.post(
    "/correlate",
    response_model=CorrelateResponse,
    summary="Recompute intelligence correlation graph, look-alikes, and NetworkX campaign clusters",
)
async def run_correlation(
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> CorrelateResponse:
    return await rebuild_correlations(db, actor=actor)


@router.get(
    "/graph",
    response_model=GraphResponse,
    summary="Fetch correlation graph nodes and edges with optional filters",
)
async def get_graph(
    campaign_id: Optional[int] = Query(default=None),
    node_type: Optional[str] = Query(default=None, description="Comma-separated node types"),
    relation_type: Optional[str] = Query(default=None, description="Comma-separated edge relation types"),
    min_weight: float = Query(default=0.0, ge=0.0, le=1.0),
    district: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> GraphResponse:
    return await get_graph_view(
        db,
        campaign_id=campaign_id,
        node_type=node_type,
        relation_type=relation_type,
        min_weight=min_weight,
        district=district,
    )


@router.get(
    "/campaigns",
    response_model=CampaignListResponse,
    summary="List discovered complaint campaign clusters",
)
async def list_campaigns(
    db: AsyncSession = Depends(get_db),
) -> CampaignListResponse:
    rows = list(
        (
            await db.execute(
                select(Campaign)
                .where(Campaign.cluster_kind == "complaint_campaign")
                .order_by(Campaign.complaint_count.desc(), Campaign.id.asc())
            )
        )
        .scalars()
        .all()
    )
    items = [_to_campaign_out(c) for c in rows]
    return CampaignListResponse(items=items, total=len(items))


@router.get(
    "/campaigns/{campaign_id}",
    response_model=CampaignOut,
    summary="Fetch single campaign cluster details",
)
async def get_campaign(
    campaign_id: int,
    db: AsyncSession = Depends(get_db),
) -> CampaignOut:
    camp = (
        await db.execute(select(Campaign).where(Campaign.id == campaign_id))
    ).scalar_one_or_none()
    if not camp:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return _to_campaign_out(camp)


@router.get(
    "/domains/{domain}/status",
    response_model=DomainStatusResponse,
    summary="Lookup domain status in local intelligence catalog (defaults to New)",
)
async def get_domain_status(
    domain: str,
    db: AsyncSession = Depends(get_db),
) -> DomainStatusResponse:
    return await lookup_domain_status(db, domain)


@router.get(
    "/lookalikes",
    response_model=LookalikeListResponse,
    summary="List detected look-alike domains compared against known domains and protected brands",
)
async def get_lookalikes(
    db: AsyncSession = Depends(get_db),
) -> LookalikeListResponse:
    items = await compute_lookalikes(db)
    return LookalikeListResponse(items=items, total=len(items))


@router.get(
    "/complaints/{complaint_id}/related",
    response_model=RelatedComplaintsResponse,
    summary="List complaints related to a specific complaint via shared indicators or campaign cluster",
)
async def related_complaints(
    complaint_id: int,
    db: AsyncSession = Depends(get_db),
) -> RelatedComplaintsResponse:
    try:
        return await get_related_complaints(db, complaint_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
