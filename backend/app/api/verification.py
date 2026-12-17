"""API routes for Module 7 human verification workflow."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext, get_actor
from app.core.database import get_db
from app.schemas.verification import (
    VerificationHistoryItem,
    VerificationQueueItem,
    VerificationStateOut,
    VerifyAssessmentRequest,
    VerifyFlagsRequest,
)
from app.services.verification import (
    apply_verification_decision,
    get_verification_history,
    get_verification_state,
    list_verification_queue,
    update_flag_confirmations,
)

router = APIRouter(tags=["Human Verification"])


@router.get("/queue", response_model=list[VerificationQueueItem])
async def get_queue(
    status: Optional[str] = Query(default=None),
    district: Optional[str] = Query(default=None),
    website_type: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[VerificationQueueItem]:
    return await list_verification_queue(db, status=status, district=district, website_type=website_type)


@router.get("/verify/{assessment_id}", response_model=VerificationStateOut)
async def read_verification(
    assessment_id: int,
    db: AsyncSession = Depends(get_db),
) -> VerificationStateOut:
    return await get_verification_state(db, assessment_id)


@router.post("/verify/{assessment_id}", response_model=VerificationStateOut)
async def submit_verification(
    assessment_id: int,
    payload: VerifyAssessmentRequest,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> VerificationStateOut:
    return await apply_verification_decision(db, assessment_id=assessment_id, payload=payload, actor=actor)


@router.post("/verify/{assessment_id}/flags", response_model=VerificationStateOut)
async def submit_flag_confirmations(
    assessment_id: int,
    payload: VerifyFlagsRequest,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> VerificationStateOut:
    return await update_flag_confirmations(db, assessment_id=assessment_id, payload=payload, actor=actor)


@router.get("/verifications/{assessment_id}/history", response_model=list[VerificationHistoryItem])
async def read_verification_history(
    assessment_id: int,
    db: AsyncSession = Depends(get_db),
) -> list[VerificationHistoryItem]:
    return await get_verification_history(db, assessment_id)
