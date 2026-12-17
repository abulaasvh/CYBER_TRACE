"""Complaints ingestion and query API endpoints."""

from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.actor import ActorContext, get_actor
from app.core.database import get_db
from app.models.complaint import Complaint, Indicator
from app.schemas.complaints import (
    ComplaintDetailResponse,
    ComplaintListItem,
    ComplaintListResponse,
    IndicatorSummary,
    UploadCommitResponse,
    UploadPreviewResponse,
)
from app.services.ingestion import build_upload_preview, commit_upload

router = APIRouter(prefix="/complaints", tags=["Complaints"])


@router.post(
    "/upload",
    response_model=UploadPreviewResponse | UploadCommitResponse,
    summary="Upload or preview an NCRP CSV/XLSX complaint export",
)
async def upload_complaints(
    file: UploadFile = File(...),
    preview: bool = Query(default=False, description="Preview columns and rows without persisting"),
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> UploadPreviewResponse | UploadCommitResponse:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if preview:
        return build_upload_preview(file.filename, content)

    return await commit_upload(db, filename=file.filename, content=content, actor=actor)


@router.get(
    "",
    response_model=ComplaintListResponse,
    summary="List complaints with search, district, and status filters",
)
async def list_complaints(
    search: Optional[str] = Query(default=None),
    district: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    batch_id: Optional[int] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=250),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> ComplaintListResponse:
    filters = []
    if search:
        like_term = f"%{search.strip()}%"
        filters.append(
            or_(
                Complaint.complaint_ref.ilike(like_term),
                Complaint.crime_additional_info.ilike(like_term),
                Complaint.category_reported.ilike(like_term),
                Complaint.district.ilike(like_term),
            )
        )
    if district:
        filters.append(Complaint.district == district)
    if status:
        filters.append(Complaint.status == status)
    if batch_id is not None:
        filters.append(Complaint.batch_id == batch_id)

    count_stmt = select(func.count(Complaint.id)).where(*filters)
    total = (await db.execute(count_stmt)).scalar_one()

    stmt = (
        select(Complaint)
        .where(*filters)
        .order_by(Complaint.id.asc())
        .limit(limit)
        .offset(offset)
    )
    complaints = (await db.execute(stmt)).scalars().all()

    complaint_ids = [c.id for c in complaints]
    indicator_counts: dict[int, int] = {}
    if complaint_ids:
        ic_stmt = (
            select(Indicator.complaint_id, func.count(Indicator.id))
            .where(Indicator.complaint_id.in_(complaint_ids))
            .group_by(Indicator.complaint_id)
        )
        for cid, cnt in (await db.execute(ic_stmt)).all():
            indicator_counts[cid] = cnt

    districts_stmt = select(Complaint.district).distinct().order_by(Complaint.district.asc())
    districts = list((await db.execute(districts_stmt)).scalars().all())

    statuses_stmt = select(Complaint.status).distinct().order_by(Complaint.status.asc())
    statuses = list((await db.execute(statuses_stmt)).scalars().all())

    items = [
        ComplaintListItem(
            id=c.id,
            complaint_ref=c.complaint_ref,
            district=c.district,
            category_reported=c.category_reported,
            sub_category=c.sub_category,
            crime_additional_info=c.crime_additional_info,
            complainant_alias=c.complainant_alias,
            amount_lost=c.amount_lost,
            incident_date=c.incident_date,
            status=c.status,
            extraction_mode=c.extraction_mode,
            batch_id=c.batch_id,
            created_at=c.created_at,
            indicator_count=indicator_counts.get(c.id, 0),
        )
        for c in complaints
    ]

    return ComplaintListResponse(items=items, total=total, districts=districts, statuses=statuses)


@router.get(
    "/{complaint_id}",
    response_model=ComplaintDetailResponse,
    summary="Fetch full complaint details and extracted indicators",
)
async def get_complaint(
    complaint_id: int,
    db: AsyncSession = Depends(get_db),
) -> ComplaintDetailResponse:
    stmt = (
        select(Complaint)
        .options(selectinload(Complaint.indicators))
        .where(Complaint.id == complaint_id)
    )
    complaint = (await db.execute(stmt)).scalar_one_or_none()
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found.")

    return ComplaintDetailResponse(
        id=complaint.id,
        complaint_ref=complaint.complaint_ref,
        district=complaint.district,
        category_reported=complaint.category_reported,
        sub_category=complaint.sub_category,
        crime_additional_info=complaint.crime_additional_info,
        complainant_alias=complaint.complainant_alias,
        amount_lost=complaint.amount_lost,
        incident_date=complaint.incident_date,
        status=complaint.status,
        extraction_mode=complaint.extraction_mode,
        batch_id=complaint.batch_id,
        created_at=complaint.created_at,
        indicator_count=len(complaint.indicators),
        raw_row=complaint.raw_row,
        indicators=[IndicatorSummary.model_validate(ind) for ind in complaint.indicators],
    )
