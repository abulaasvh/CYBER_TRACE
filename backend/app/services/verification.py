"""Module 7: Mandatory human verification, per-flag review, and immutable history."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.models.complaint import Complaint
from app.models.governance import RiskAssessment, Verification, VerificationHistory
from app.models.intelligence import WebsiteScan
from app.schemas.verification import (
    VerificationHistoryItem,
    VerificationQueueItem,
    VerificationStateOut,
    VerifyAssessmentRequest,
    VerifyFlagsRequest,
)
from app.services.audit import record_audit
from app.services.config_loader import load_yaml_config

REMARKS_REQUIRED_DECISIONS = {"Rejected", "Modified", "False Positive"}
MIN_REMARKS_LEN = 10


def _level_for_percentage(pct: float) -> str:
    try:
        cfg = load_yaml_config("risk_rules.yaml")
        th = cfg.get("thresholds", {}) or {}
    except FileNotFoundError:
        th = {}
    crit = float(th.get("critical", 75.0))
    high = float(th.get("high", 50.0))
    med = float(th.get("medium", 25.0))
    if pct >= crit:
        return "Critical"
    if pct >= high:
        return "High"
    if pct >= med:
        return "Medium"
    return "Low"


def _recompute_verified_score(
    assess: RiskAssessment,
    dismissed_ids: set[str],
) -> tuple[float, str, list[str]]:
    raw_rules = assess.triggered_rules if isinstance(assess.triggered_rules, list) else []
    applicable_weight = 0.0
    triggered_weight = 0.0
    confirmed_ids: list[str] = []
    for r in raw_rules:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id", ""))
        w = float(r.get("weight", 0.0))
        if r.get("applicable", True):
            applicable_weight += w
        if r.get("triggered", False):
            if rid not in dismissed_ids:
                triggered_weight += w
                confirmed_ids.append(rid)
    pct = round((triggered_weight / applicable_weight) * 100.0, 1) if applicable_weight > 0 else 0.0
    return pct, _level_for_percentage(pct), confirmed_ids


def _snapshot(ver: Optional[Verification]) -> Optional[dict]:
    if ver is None:
        return None
    return {
        "decision": ver.decision,
        "final_category": ver.final_category,
        "remarks": ver.remarks,
        "confirmed_flag_ids": list(ver.confirmed_flag_ids or []),
        "dismissed_flag_ids": list(ver.dismissed_flag_ids or []),
        "verified_risk_percentage": ver.verified_risk_percentage,
        "verified_risk_level": ver.verified_risk_level,
        "evidence_refs": list(ver.evidence_refs or []),
        "supervisor_approved": bool(ver.supervisor_approved),
        "supervisor_approved_by": ver.supervisor_approved_by,
        "verified_by": ver.verified_by,
    }


def _to_state_out(assess: RiskAssessment, ver: Optional[Verification]) -> VerificationStateOut:
    raw_rules = assess.triggered_rules if isinstance(assess.triggered_rules, list) else []
    default_confirmed = [
        str(r.get("id", "")) for r in raw_rules if isinstance(r, dict) and r.get("triggered", False)
    ]
    return VerificationStateOut(
        assessment_id=assess.id,
        complaint_id=assess.complaint_id,
        domain=assess.domain,
        decision=ver.decision if ver else assess.verification_status,
        final_category=ver.final_category if ver else None,
        remarks=ver.remarks if ver else None,
        confirmed_flag_ids=list(ver.confirmed_flag_ids) if ver and ver.confirmed_flag_ids is not None else default_confirmed,
        dismissed_flag_ids=list(ver.dismissed_flag_ids or []) if ver else [],
        ai_risk_percentage=assess.score_percentage,
        ai_risk_level=assess.risk_level,
        ai_website_type=assess.ai_website_type,
        ai_confidence=assess.ai_confidence,
        verified_risk_percentage=ver.verified_risk_percentage if ver else None,
        verified_risk_level=ver.verified_risk_level if ver else None,
        evidence_refs=list(ver.evidence_refs or []) if ver else [],
        supervisor_approved=bool(ver.supervisor_approved) if ver else False,
        supervisor_approved_by=ver.supervisor_approved_by if ver else None,
        supervisor_approved_at=ver.supervisor_approved_at if ver else None,
        verified_by=ver.verified_by if ver else None,
        verified_at=ver.verified_at if ver else None,
    )


async def get_verification_state(db: AsyncSession, assessment_id: int) -> VerificationStateOut:
    assess = (
        await db.execute(select(RiskAssessment).where(RiskAssessment.id == assessment_id))
    ).scalar_one_or_none()
    if assess is None:
        raise HTTPException(status_code=404, detail=f"Assessment {assessment_id} not found.")
    ver = (
        await db.execute(select(Verification).where(Verification.assessment_id == assessment_id))
    ).scalar_one_or_none()
    return _to_state_out(assess, ver)


async def list_verification_queue(
    db: AsyncSession,
    *,
    status: Optional[str] = None,
    district: Optional[str] = None,
    website_type: Optional[str] = None,
) -> list[VerificationQueueItem]:
    rows = (
        await db.execute(
            select(RiskAssessment, WebsiteScan, Complaint, Verification)
            .outerjoin(WebsiteScan, RiskAssessment.scan_id == WebsiteScan.id)
            .outerjoin(Complaint, RiskAssessment.complaint_id == Complaint.id)
            .outerjoin(Verification, Verification.assessment_id == RiskAssessment.id)
            .order_by(RiskAssessment.score_percentage.desc(), RiskAssessment.id.desc())
        )
    ).all()

    items: list[VerificationQueueItem] = []
    for assess, scan, comp, ver in rows:
        cur_status = ver.decision if ver else assess.verification_status
        if status and cur_status.lower() != status.strip().lower():
            continue
        if district and (not comp or comp.district.lower() != district.strip().lower()):
            continue
        if website_type and assess.ai_website_type.lower() != website_type.strip().lower():
            continue
        items.append(
            VerificationQueueItem(
                assessment_id=assess.id,
                scan_id=scan.id if scan else None,
                complaint_id=comp.id if comp else None,
                complaint_ref=comp.complaint_ref if comp else None,
                district=comp.district if comp else None,
                domain=assess.domain,
                url=scan.original_url if scan else assess.domain,
                ai_website_type=assess.ai_website_type,
                ai_confidence=assess.ai_confidence,
                ai_risk_percentage=assess.score_percentage,
                ai_risk_level=assess.risk_level,
                recommended_action=assess.recommended_action,
                verification_status=cur_status,
                final_category=ver.final_category if ver else None,
                verified_risk_percentage=ver.verified_risk_percentage if ver else None,
                verified_risk_level=ver.verified_risk_level if ver else None,
                supervisor_approved=bool(ver.supervisor_approved) if ver else False,
                red_flag_count=assess.red_flag_count,
                has_screenshot=bool(scan and scan.screenshot_path and Path(scan.screenshot_path).exists()),
                computed_at=assess.computed_at,
            )
        )
    return items


async def apply_verification_decision(
    db: AsyncSession,
    *,
    assessment_id: int,
    payload: VerifyAssessmentRequest,
    actor: ActorContext,
) -> VerificationStateOut:
    assess = (
        await db.execute(select(RiskAssessment).where(RiskAssessment.id == assessment_id))
    ).scalar_one_or_none()
    if assess is None:
        raise HTTPException(status_code=404, detail=f"Assessment {assessment_id} not found.")

    ver = (
        await db.execute(select(Verification).where(Verification.assessment_id == assessment_id))
    ).scalar_one_or_none()
    prev_state = _snapshot(ver)
    now = datetime.now(timezone.utc)
    clean_remarks = (payload.remarks or "").strip()

    if payload.decision == "ApproveNotice":
        if actor.role not in {"supervisor", "admin"}:
            raise HTTPException(
                status_code=403,
                detail="Only a supervisor or admin can approve an assessment for notice generation.",
            )
        if ver is None or ver.decision not in {"Confirmed", "Modified"}:
            raise HTTPException(
                status_code=400,
                detail="Only Confirmed or Modified verifications can be approved for notice generation.",
            )
        ver.supervisor_approved = True
        ver.supervisor_approved_by = actor.name
        ver.supervisor_approved_at = now
        if clean_remarks:
            ver.remarks = f"{ver.remarks}\n[Supervisor Approval] {clean_remarks}" if ver.remarks else clean_remarks
        action_label = "supervisor_approve_notice"
    else:
        if payload.decision in REMARKS_REQUIRED_DECISIONS and len(clean_remarks) < MIN_REMARKS_LEN:
            raise HTTPException(
                status_code=400,
                detail=f"Remarks of at least {MIN_REMARKS_LEN} characters are required for '{payload.decision}'.",
            )
        if payload.decision == "Modified" and not (payload.final_category or "").strip():
            raise HTTPException(
                status_code=400,
                detail="A new final_category must be chosen when decision is 'Modified'.",
            )

        if payload.decision == "Confirmed":
            final_cat = assess.ai_website_type
        elif payload.decision == "Modified":
            final_cat = str(payload.final_category).strip()
        elif payload.decision == "False Positive":
            final_cat = "Benign"
        else:
            final_cat = None

        scan = (
            await db.execute(select(WebsiteScan).where(WebsiteScan.id == assess.scan_id))
        ).scalar_one_or_none() if assess.scan_id else None
        ev_refs = list(payload.evidence_refs or [])
        if not ev_refs and scan:
            ev_refs.append(f"scan:{scan.id}")
            if scan.screenshot_sha256:
                ev_refs.append(f"screenshot_sha256:{scan.screenshot_sha256}")

        if ver is None:
            dismissed_set: set[str] = set()
            v_pct, v_lvl, confirmed_ids = _recompute_verified_score(assess, dismissed_set)
            ver = Verification(
                assessment_id=assess.id,
                complaint_id=assess.complaint_id,
                decision=payload.decision,
                final_category=final_cat,
                remarks=clean_remarks or None,
                confirmed_flag_ids=confirmed_ids,
                dismissed_flag_ids=[],
                verified_risk_percentage=v_pct,
                verified_risk_level=v_lvl,
                evidence_refs=ev_refs,
                supervisor_approved=False,
                verified_by=actor.name,
                verified_at=now,
            )
            db.add(ver)
        else:
            ver.decision = payload.decision
            ver.final_category = final_cat
            ver.remarks = clean_remarks or ver.remarks
            if ev_refs:
                ver.evidence_refs = ev_refs
            # Any new analyst decision resets supervisor approval unless decision stays Confirmed/Modified by supervisor
            if payload.decision not in {"Confirmed", "Modified"}:
                ver.supervisor_approved = False
                ver.supervisor_approved_by = None
                ver.supervisor_approved_at = None
            ver.verified_by = actor.name
            ver.verified_at = now
            if ver.verified_risk_percentage is None:
                v_pct, v_lvl, confirmed_ids = _recompute_verified_score(
                    assess, set(ver.dismissed_flag_ids or [])
                )
                ver.confirmed_flag_ids = confirmed_ids
                ver.verified_risk_percentage = v_pct
                ver.verified_risk_level = v_lvl

        # Mirror verification status only; never touch AI recommendation fields
        assess.verification_status = payload.decision
        action_label = f"verify_{payload.decision.lower().replace(' ', '_')}"

    await db.flush()
    new_state = _snapshot(ver)
    db.add(
        VerificationHistory(
            assessment_id=assess.id,
            actor=actor.name,
            actor_role=actor.role,
            action=action_label,
            previous_state=prev_state,
            new_state=new_state,
            remarks=clean_remarks or None,
            created_at=now,
        )
    )
    await record_audit(
        db,
        actor=actor.name,
        actor_role=actor.role,
        action=action_label,
        entity_type="risk_assessment",
        entity_id=str(assess.id),
        details={"decision": ver.decision, "final_category": ver.final_category, "supervisor_approved": ver.supervisor_approved},
    )
    await db.commit()
    await db.refresh(ver)
    return _to_state_out(assess, ver)


async def update_flag_confirmations(
    db: AsyncSession,
    *,
    assessment_id: int,
    payload: VerifyFlagsRequest,
    actor: ActorContext,
) -> VerificationStateOut:
    assess = (
        await db.execute(select(RiskAssessment).where(RiskAssessment.id == assessment_id))
    ).scalar_one_or_none()
    if assess is None:
        raise HTTPException(status_code=404, detail=f"Assessment {assessment_id} not found.")

    ver = (
        await db.execute(select(Verification).where(Verification.assessment_id == assessment_id))
    ).scalar_one_or_none()
    prev_state = _snapshot(ver)
    now = datetime.now(timezone.utc)

    raw_rules = assess.triggered_rules if isinstance(assess.triggered_rules, list) else []
    triggered_ids = {
        str(r.get("id", "")) for r in raw_rules if isinstance(r, dict) and r.get("triggered", False)
    }
    dismissed_set = {fid for fid in payload.dismissed_flag_ids if fid in triggered_ids}
    if payload.confirmed_flag_ids:
        explicit_confirmed = {fid for fid in payload.confirmed_flag_ids if fid in triggered_ids}
        dismissed_set = dismissed_set | (triggered_ids - explicit_confirmed)

    v_pct, v_lvl, confirmed_ids = _recompute_verified_score(assess, dismissed_set)

    if ver is None:
        ver = Verification(
            assessment_id=assess.id,
            complaint_id=assess.complaint_id,
            decision=assess.verification_status or "Pending",
            final_category=None,
            remarks=(payload.remarks or "").strip() or None,
            confirmed_flag_ids=confirmed_ids,
            dismissed_flag_ids=sorted(dismissed_set),
            verified_risk_percentage=v_pct,
            verified_risk_level=v_lvl,
            evidence_refs=[],
            supervisor_approved=False,
            verified_by=actor.name,
            verified_at=now,
        )
        db.add(ver)
    else:
        ver.confirmed_flag_ids = confirmed_ids
        ver.dismissed_flag_ids = sorted(dismissed_set)
        ver.verified_risk_percentage = v_pct
        ver.verified_risk_level = v_lvl
        if (payload.remarks or "").strip():
            ver.remarks = payload.remarks.strip()
        ver.verified_by = actor.name
        ver.verified_at = now

    await db.flush()
    db.add(
        VerificationHistory(
            assessment_id=assess.id,
            actor=actor.name,
            actor_role=actor.role,
            action="update_flag_confirmations",
            previous_state=prev_state,
            new_state=_snapshot(ver),
            remarks=(payload.remarks or "").strip() or None,
            created_at=now,
        )
    )
    await record_audit(
        db,
        actor=actor.name,
        actor_role=actor.role,
        action="update_flag_confirmations",
        entity_type="risk_assessment",
        entity_id=str(assess.id),
        details={
            "confirmed_count": len(confirmed_ids),
            "dismissed_count": len(dismissed_set),
            "verified_risk_percentage": v_pct,
        },
    )
    await db.commit()
    await db.refresh(ver)
    return _to_state_out(assess, ver)


async def get_verification_history(
    db: AsyncSession,
    assessment_id: int,
) -> list[VerificationHistoryItem]:
    rows = (
        await db.execute(
            select(VerificationHistory)
            .where(VerificationHistory.assessment_id == assessment_id)
            .order_by(VerificationHistory.id.asc())
        )
    ).scalars().all()
    return [
        VerificationHistoryItem(
            id=r.id,
            assessment_id=r.assessment_id,
            actor=r.actor,
            actor_role=r.actor_role,
            action=r.action,
            previous_state=r.previous_state,
            new_state=r.new_state,
            remarks=r.remarks,
            created_at=r.created_at,
        )
        for r in rows
    ]
