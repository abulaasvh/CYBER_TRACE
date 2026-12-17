"""API endpoints for Module 6: Risk assessment, consolidated records, and admin-editable risk rules."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext, get_actor
from app.core.database import get_db
from app.models.governance import RiskAssessment
from app.models.intelligence import WebsiteScan
from app.schemas.risk import (
    AssessmentListResponse,
    ConsolidatedRecordsResponse,
    RiskAssessmentOut,
    RiskRulesConfigPayload,
)
from app.services.risk import (
    _to_assessment_out,
    assess_scan_risk,
    build_consolidated_records,
    load_risk_rules_config,
    save_risk_rules_config,
)

router = APIRouter(tags=["Risk & Classification"])


@router.post(
    "/assess/{scan_id}",
    response_model=RiskAssessmentOut,
    summary="Run configurable YAML risk engine and dual website classification for a scan",
)
async def assess_scan(
    scan_id: int,
    use_llm: bool = True,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> RiskAssessmentOut:
    scan = (
        await db.execute(select(WebsiteScan).where(WebsiteScan.id == scan_id))
    ).scalar_one_or_none()
    if not scan:
        raise HTTPException(status_code=404, detail="Scan record not found.")
    return await assess_scan_risk(db, scan=scan, use_llm=use_llm, actor=actor)


@router.get(
    "/assessments",
    response_model=AssessmentListResponse,
    summary="List all computed risk assessments",
)
async def list_assessments(
    db: AsyncSession = Depends(get_db),
) -> AssessmentListResponse:
    rows = (
        await db.execute(
            select(RiskAssessment, WebsiteScan)
            .outerjoin(WebsiteScan, WebsiteScan.id == RiskAssessment.scan_id)
            .order_by(RiskAssessment.score_percentage.desc(), RiskAssessment.id.desc())
        )
    ).all()
    items = [_to_assessment_out(a, scan=s) for a, s in rows]
    return AssessmentListResponse(items=items, total=len(items))


@router.get(
    "/assessments/{assessment_id}",
    response_model=RiskAssessmentOut,
    summary="Get full risk assessment detail by ID",
)
async def get_assessment(
    assessment_id: int,
    db: AsyncSession = Depends(get_db),
) -> RiskAssessmentOut:
    row = (
        await db.execute(
            select(RiskAssessment, WebsiteScan)
            .outerjoin(WebsiteScan, WebsiteScan.id == RiskAssessment.scan_id)
            .where(RiskAssessment.id == assessment_id)
        )
    ).one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Risk assessment not found.")
    a, s = row
    return _to_assessment_out(a, scan=s)


@router.get(
    "/records",
    response_model=ConsolidatedRecordsResponse,
    summary="Return Section C consolidated investigative records",
)
async def get_consolidated_records(
    db: AsyncSession = Depends(get_db),
) -> ConsolidatedRecordsResponse:
    items = await build_consolidated_records(db)
    return ConsolidatedRecordsResponse(items=items, total=len(items))


@router.get(
    "/config/risk-rules",
    response_model=RiskRulesConfigPayload,
    summary="Read current configurable risk_rules.yaml",
)
async def read_risk_rules() -> RiskRulesConfigPayload:
    return RiskRulesConfigPayload.model_validate(load_risk_rules_config())


@router.put(
    "/config/risk-rules",
    response_model=RiskRulesConfigPayload,
    summary="Update configurable risk_rules.yaml (admin only, audit logged)",
)
async def update_risk_rules(
    payload: RiskRulesConfigPayload,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> RiskRulesConfigPayload:
    if actor.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin role required to update risk rules configuration.",
        )
    saved = await save_risk_rules_config(db, payload=payload, actor=actor)
    return RiskRulesConfigPayload.model_validate(saved)
