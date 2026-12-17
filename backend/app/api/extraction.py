"""API endpoints for indicator extraction (/analyze, /indicators, /complaints/{id}/indicators)."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext, get_actor
from app.core.database import get_db
from app.models.complaint import Complaint, Indicator
from app.schemas.extraction import (
    AnalyzeRequest,
    AnalyzeResponse,
    ComplaintIndicatorsResponse,
    IndicatorListResponse,
    IndicatorOut,
    OffsetSpan,
)
from app.services.extraction import analyze_complaints

router = APIRouter(tags=["Extraction"])


def _to_indicator_out(ind: Indicator, complaint_ref: Optional[str] = None) -> IndicatorOut:
    raw_sources = ind.sources if isinstance(ind.sources, list) and ind.sources else [ind.source]
    raw_offsets = ind.offsets if isinstance(ind.offsets, list) else []
    offsets = [
        OffsetSpan(start=int(o["start"]), end=int(o["end"]))
        for o in raw_offsets
        if isinstance(o, dict) and "start" in o and "end" in o
    ]
    return IndicatorOut(
        id=ind.id,
        complaint_id=ind.complaint_id,
        complaint_ref=complaint_ref,
        indicator_type=ind.indicator_type,
        value=ind.value,
        normalized_value=ind.normalized_value,
        source=ind.source,
        sources=[str(s) for s in raw_sources],
        offsets=offsets,
        confidence=ind.confidence,
        status_label=ind.status_label,
        context_note=ind.context_note,
        created_at=ind.created_at,
    )


@router.post(
    "/analyze",
    response_model=AnalyzeResponse,
    summary="Extract cyber indicators for selected complaints (Regex + English spaCy + Ollama with fallback)",
)
async def run_analysis(
    payload: AnalyzeRequest,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> AnalyzeResponse:
    return await analyze_complaints(
        db,
        complaint_ids=payload.complaint_ids,
        analyze_all=payload.analyze_all,
        use_llm=payload.use_llm,
        actor=actor,
    )


@router.get(
    "/indicators",
    response_model=IndicatorListResponse,
    summary="List extracted indicators with type, source, and search filters",
)
async def list_indicators(
    complaint_id: Optional[int] = Query(default=None),
    indicator_type: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> IndicatorListResponse:
    filters = []
    if complaint_id is not None:
        filters.append(Indicator.complaint_id == complaint_id)
    if indicator_type:
        filters.append(Indicator.indicator_type == indicator_type)
    if source:
        filters.append(Indicator.source == source)
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                Indicator.normalized_value.ilike(term),
                Indicator.value.ilike(term),
            )
        )

    total = (await db.execute(select(func.count(Indicator.id)).where(*filters))).scalar_one()

    stmt = (
        select(Indicator, Complaint.complaint_ref)
        .join(Complaint, Complaint.id == Indicator.complaint_id)
        .where(*filters)
        .order_by(Indicator.id.asc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await db.execute(stmt)).all()

    counts_stmt = (
        select(Indicator.indicator_type, func.count(Indicator.id))
        .where(*filters)
        .group_by(Indicator.indicator_type)
    )
    counts_by_type = {t: c for t, c in (await db.execute(counts_stmt)).all()}

    items = [_to_indicator_out(ind, complaint_ref=ref) for ind, ref in rows]
    return IndicatorListResponse(items=items, total=total, counts_by_type=counts_by_type)


@router.get(
    "/complaints/{complaint_id}/indicators",
    response_model=ComplaintIndicatorsResponse,
    summary="Fetch extracted indicators and extraction mode for a single complaint",
)
async def get_complaint_indicators(
    complaint_id: int,
    db: AsyncSession = Depends(get_db),
) -> ComplaintIndicatorsResponse:
    comp = (
        await db.execute(select(Complaint).where(Complaint.id == complaint_id))
    ).scalar_one_or_none()
    if not comp:
        raise HTTPException(status_code=404, detail="Complaint not found.")

    inds = (
        await db.execute(
            select(Indicator)
            .where(Indicator.complaint_id == complaint_id)
            .order_by(Indicator.id.asc())
        )
    ).scalars().all()

    counts: dict[str, int] = {}
    items: list[IndicatorOut] = []
    for ind in inds:
        counts[ind.indicator_type] = counts.get(ind.indicator_type, 0) + 1
        items.append(_to_indicator_out(ind, complaint_ref=comp.complaint_ref))

    return ComplaintIndicatorsResponse(
        complaint_id=comp.id,
        complaint_ref=comp.complaint_ref,
        extraction_mode=comp.extraction_mode,
        fallback_used=(comp.extraction_mode == "regex_fallback"),
        indicators=items,
        counts_by_type=counts,
    )
