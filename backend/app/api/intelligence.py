"""API endpoints for Domain Intelligence, Blacklist Status, Payment Red Flags, and Infrastructure Clusters."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext, get_actor
from app.core.database import get_db
from app.models.intelligence import WebsiteScan
from app.schemas.intelligence import (
    BlacklistStatusResponse,
    DomainHistoryResponse,
    DomainIntelResponse,
    InfrastructureClustersResponse,
    PaymentIntelResponse,
)
from app.services.domain_intel import (
    evaluate_blacklist_status,
    get_domain_history,
    get_or_refresh_domain_intel,
)
from app.services.infra_correlation import build_infrastructure_clusters
from app.services.payments import analyze_scan_payment

router = APIRouter(tags=["Domain & Payment Intelligence"])


@router.get(
    "/domains/{domain}/intel",
    response_model=DomainIntelResponse,
    summary="Get cached or fixture/live domain intelligence (RDAP, DNS, ASN, SSL)",
)
async def get_domain_intel(
    domain: str,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> DomainIntelResponse:
    return await get_or_refresh_domain_intel(db, domain, force_refresh=False, actor=actor)


@router.post(
    "/domains/{domain}/refresh-intel",
    response_model=DomainIntelResponse,
    summary="Refresh domain intelligence from configured fixture or guarded live source",
)
async def refresh_domain_intel(
    domain: str,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> DomainIntelResponse:
    return await get_or_refresh_domain_intel(db, domain, force_refresh=True, actor=actor)


@router.get(
    "/domains/{domain}/blacklist",
    response_model=BlacklistStatusResponse,
    summary="Evaluate domain against configured local/internal blacklist sources",
)
async def get_domain_blacklist(
    domain: str,
    db: AsyncSession = Depends(get_db),
) -> BlacklistStatusResponse:
    return await evaluate_blacklist_status(db, domain)


@router.get(
    "/domains/{domain}/history",
    response_model=DomainHistoryResponse,
    summary="Fetch historical DNS/IP/nameserver changes for a domain",
)
async def domain_history(
    domain: str,
    db: AsyncSession = Depends(get_db),
) -> DomainHistoryResponse:
    return await get_domain_history(db, domain)


@router.get(
    "/scans/{scan_id}/payment",
    response_model=PaymentIntelResponse,
    summary="Analyze stored website scan for payment modes, gateway cues, and 16 weighted red flags",
)
async def get_scan_payment(
    scan_id: int,
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> PaymentIntelResponse:
    scan = (
        await db.execute(select(WebsiteScan).where(WebsiteScan.id == scan_id))
    ).scalar_one_or_none()
    if not scan:
        raise HTTPException(status_code=404, detail="Scan record not found.")
    return await analyze_scan_payment(db, scan=scan, actor=actor)


@router.get(
    "/infrastructure/clusters",
    response_model=InfrastructureClustersResponse,
    summary="Compute and return infrastructure clusters (IP, NS, SSL cert, registrar, redirects)",
)
async def get_infrastructure_clusters(
    db: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_actor),
) -> InfrastructureClustersResponse:
    return await build_infrastructure_clusters(db, actor=actor)
