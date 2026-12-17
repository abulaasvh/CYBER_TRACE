"""API routes for Module 8: Evidence vault, timeline, exports, and draft Section 79(3)(b) notices."""

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext, get_actor, require_authenticated
from app.core.database import get_db
from app.models.governance import DraftNotice, EvidenceRecord
from app.services.audit import record_audit
from app.services.evidence import verify_vault_chain
from app.services.reports import (
    build_campaign_timeline,
    build_website_timeline,
    export_consolidated_records,
    generate_draft_notice,
)

router = APIRouter(tags=["Evidence, Timeline, Exports & Notices"])


class GenerateNoticeRequest(BaseModel):
    intermediary: str = "[Intermediary Name Placeholder]"
    format: str = "pdf"


@router.get("/evidence")
async def list_evidence(
    scan_id: Optional[int] = Query(default=None),
    artifact_type: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    stmt = select(EvidenceRecord).order_by(EvidenceRecord.id.desc())
    if scan_id is not None:
        stmt = stmt.where(EvidenceRecord.scan_id == scan_id)
    if artifact_type:
        stmt = stmt.where(EvidenceRecord.artifact_type == artifact_type)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": r.id,
            "complaint_id": r.complaint_id,
            "scan_id": r.scan_id,
            "artifact_type": r.artifact_type,
            "file_path": r.file_path,
            "sha256": r.sha256,
            "prev_hash": r.prev_hash,
            "chain_hash": r.chain_hash,
            "source_ref": r.source_ref,
            "metadata_json": r.metadata_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/evidence/{evidence_id}")
async def get_evidence_detail(
    evidence_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict:
    r = (await db.execute(select(EvidenceRecord).where(EvidenceRecord.id == evidence_id))).scalar_one_or_none()
    if r is None:
        raise HTTPException(status_code=404, detail=f"Evidence record {evidence_id} not found.")
    return {
        "id": r.id,
        "complaint_id": r.complaint_id,
        "scan_id": r.scan_id,
        "artifact_type": r.artifact_type,
        "file_path": r.file_path,
        "sha256": r.sha256,
        "prev_hash": r.prev_hash,
        "chain_hash": r.chain_hash,
        "source_ref": r.source_ref,
        "metadata_json": r.metadata_json,
        "created_at": r.created_at.isoformat(),
    }


@router.get("/evidence/{evidence_id}/file")
async def download_evidence_file(
    evidence_id: int,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
):
    """Serve evidence file read-only ONLY to authenticated requests, with access audit logging."""
    require_authenticated(actor)
    r = (await db.execute(select(EvidenceRecord).where(EvidenceRecord.id == evidence_id))).scalar_one_or_none()
    if r is None:
        raise HTTPException(status_code=404, detail=f"Evidence record {evidence_id} not found.")
    fp = Path(r.file_path)
    if not fp.exists():
        raise HTTPException(status_code=404, detail="Evidence file missing on disk.")

    await record_audit(
        db,
        actor=actor.name,
        actor_role=actor.role,
        action="access_evidence_file",
        entity_type="evidence_record",
        entity_id=str(r.id),
        details={"artifact_type": r.artifact_type, "sha256": r.sha256},
    )
    await db.commit()
    return FileResponse(path=str(fp), filename=fp.name)


@router.post("/evidence/verify-vault")
async def verify_evidence_vault(
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> dict:
    res = await verify_vault_chain(db)
    await record_audit(
        db,
        actor=actor.name,
        actor_role=actor.role,
        action="verify_evidence_vault",
        entity_type="evidence_vault",
        entity_id="all",
        details={"valid": res["valid"], "checked": res["checked_records"]},
    )
    await db.commit()
    return res


@router.get("/timeline/{website_id}")
async def get_website_timeline(
    website_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await build_website_timeline(db, website_id)


@router.get("/timeline/campaign/{campaign_id}")
async def get_campaign_timeline(
    campaign_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await build_campaign_timeline(db, campaign_id)


@router.get("/export")
async def export_records(
    format: str = Query(default="csv", pattern="^(csv|xlsx)$"),
    district: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    verification_status: Optional[str] = Query(default=None),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
):
    data, media_type, filename = await export_consolidated_records(
        db,
        fmt=format,
        actor=actor,
        district=district,
        risk_level=risk_level,
        verification_status=verification_status,
        date_from=date_from,
        date_to=date_to,
    )
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/notice/{assessment_id}")
async def create_notice(
    assessment_id: int,
    payload: GenerateNoticeRequest,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> dict:
    notice = await generate_draft_notice(
        db,
        assessment_id=assessment_id,
        intermediary=payload.intermediary,
        fmt=payload.format,
        actor=actor,
    )
    return {
        "id": notice.id,
        "assessment_id": notice.assessment_id,
        "complaint_id": notice.complaint_id,
        "domain": notice.domain,
        "verified_category": notice.verified_category,
        "intermediary": notice.intermediary,
        "format": notice.format,
        "file_path": notice.file_path,
        "file_sha256": notice.file_sha256,
        "evidence_sha256": notice.evidence_sha256,
        "confirmed_flags_json": notice.confirmed_flags_json,
        "generated_by": notice.generated_by,
        "created_at": notice.created_at.isoformat(),
    }


@router.get("/notices")
async def list_notices(db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = (await db.execute(select(DraftNotice).order_by(DraftNotice.id.desc()))).scalars().all()
    return [
        {
            "id": n.id,
            "assessment_id": n.assessment_id,
            "complaint_id": n.complaint_id,
            "domain": n.domain,
            "verified_category": n.verified_category,
            "intermediary": n.intermediary,
            "format": n.format,
            "file_sha256": n.file_sha256,
            "evidence_sha256": n.evidence_sha256,
            "confirmed_flags_json": n.confirmed_flags_json,
            "generated_by": n.generated_by,
            "created_at": n.created_at.isoformat(),
        }
        for n in rows
    ]


@router.get("/notices/{notice_id}/file")
async def download_notice_file(
    notice_id: int,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
):
    n = (await db.execute(select(DraftNotice).where(DraftNotice.id == notice_id))).scalar_one_or_none()
    if n is None:
        raise HTTPException(status_code=404, detail=f"Notice {notice_id} not found.")
    fp = Path(n.file_path)
    if not fp.exists():
        raise HTTPException(status_code=404, detail="Notice file missing on disk.")
    await record_audit(
        db,
        actor=actor.name,
        actor_role=actor.role,
        action="download_draft_notice",
        entity_type="draft_notice",
        entity_id=str(n.id),
        details={"format": n.format, "file_sha256": n.file_sha256},
    )
    await db.commit()
    media = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        if n.format == "docx"
        else "application/pdf"
    )
    return FileResponse(path=str(fp), filename=fp.name, media_type=media)
