"""API endpoints for passive website scanning, evidence screenshots, and SHA-256 verification."""

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext, get_actor
from app.core.database import get_db
from app.models.complaint import Complaint
from app.models.intelligence import WebsiteScan
from app.schemas.scans import (
    ScanBatchResponse,
    ScanListResponse,
    ScanRequest,
    VerifyIntegrityResponse,
    WebsiteScanOut,
)
from app.services.scanner_client import run_scans, to_scan_out, verify_scan_integrity

router = APIRouter(tags=["Website Investigation"])


@router.post(
    "/scan",
    response_model=ScanBatchResponse,
    summary="Passively scan URLs, indicator IDs, or indicators of selected complaints",
)
async def trigger_scan(
    payload: ScanRequest,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> ScanBatchResponse:
    return await run_scans(db, req=payload, actor=actor)


@router.get(
    "/scans",
    response_model=ScanListResponse,
    summary="List website scans with optional status, failure, and search filters",
)
async def list_scans(
    complaint_id: Optional[int] = Query(default=None),
    failure_reason: Optional[str] = Query(default=None),
    outcome: Optional[str] = Query(default=None, description="succeeded | failed"),
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> ScanListResponse:
    filters = []
    if complaint_id is not None:
        filters.append(WebsiteScan.complaint_id == complaint_id)
    if failure_reason:
        filters.append(WebsiteScan.failure_reason == failure_reason)
    if outcome == "succeeded":
        filters.append(WebsiteScan.failure_reason.is_(None))
    elif outcome == "failed":
        filters.append(WebsiteScan.failure_reason.is_not(None))
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                WebsiteScan.original_url.ilike(term),
                WebsiteScan.final_url.ilike(term),
                WebsiteScan.page_title.ilike(term),
            )
        )

    total = (await db.execute(select(func.count(WebsiteScan.id)).where(*filters))).scalar_one()

    stmt = (
        select(WebsiteScan, Complaint.complaint_ref)
        .outerjoin(Complaint, Complaint.id == WebsiteScan.complaint_id)
        .where(*filters)
        .order_by(WebsiteScan.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await db.execute(stmt)).all()
    items = [to_scan_out(scan, complaint_ref=ref) for scan, ref in rows]
    return ScanListResponse(items=items, total=total)


@router.get(
    "/scans/{scan_id}",
    response_model=WebsiteScanOut,
    summary="Fetch full website scan details",
)
async def get_scan(
    scan_id: int,
    db: AsyncSession = Depends(get_db),
) -> WebsiteScanOut:
    row = (
        await db.execute(
            select(WebsiteScan, Complaint.complaint_ref)
            .outerjoin(Complaint, Complaint.id == WebsiteScan.complaint_id)
            .where(WebsiteScan.id == scan_id)
        )
    ).one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Scan record not found.")
    scan, ref = row
    return to_scan_out(scan, complaint_ref=ref)


@router.get(
    "/scans/{scan_id}/screenshot",
    summary="Serve stored website scan PNG screenshot read-only",
)
async def get_scan_screenshot(
    scan_id: int,
    db: AsyncSession = Depends(get_db),
):
    scan = (
        await db.execute(select(WebsiteScan).where(WebsiteScan.id == scan_id))
    ).scalar_one_or_none()
    if not scan or not scan.screenshot_path:
        raise HTTPException(status_code=404, detail="Screenshot not available for this scan.")
    path = Path(scan.screenshot_path)
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="Screenshot file missing on disk.")
    headers = {}
    if scan.screenshot_sha256:
        headers["X-Evidence-SHA256"] = scan.screenshot_sha256
    return FileResponse(path=path, media_type="image/png", headers=headers)


@router.post(
    "/scans/{scan_id}/verify-integrity",
    response_model=VerifyIntegrityResponse,
    summary="Recompute SHA-256 of stored scan artifacts and report match or mismatch",
)
async def verify_scan(
    scan_id: int,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> VerifyIntegrityResponse:
    scan = (
        await db.execute(select(WebsiteScan).where(WebsiteScan.id == scan_id))
    ).scalar_one_or_none()
    if not scan:
        raise HTTPException(status_code=404, detail="Scan record not found.")
    return await verify_scan_integrity(db, scan=scan, actor=actor)
