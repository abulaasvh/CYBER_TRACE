"""Backend orchestrator for calling the isolated Playwright scanner, persisting evidence & SHA-256."""

import asyncio
import base64
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Any, Optional
from urllib.parse import urlparse
import uuid

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.core.config import settings
from app.core.integrity import sha256_bytes, verify_file_sha256
from app.models.complaint import Complaint, Indicator
from app.models.governance import EvidenceRecord
from app.models.intelligence import WebsiteScan
from app.schemas.scans import (
    IntegrityArtifactCheck,
    ScanBatchResponse,
    ScanRequest,
    VerifyIntegrityResponse,
    WebsiteScanOut,
)
from app.services.audit import record_audit
from app.services.config_loader import load_yaml_config
from app.services.evidence import append_evidence_record

# Per-domain concurrency lock (one scan at a time per domain) and rate limiter
_domain_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
_domain_last_scan: dict[str, float] = {}


def _load_scan_config() -> dict[str, Any]:
    try:
        return load_yaml_config("scan_allowlist.yaml")
    except FileNotFoundError:
        return {"allow_external_scan": False, "limits": {}, "allowed_hosts": []}


def _load_suspicious_claims() -> list[dict[str, str]]:
    try:
        cfg = load_yaml_config("suspicious_claims.yaml")
        return list(cfg.get("claims", []) or [])
    except FileNotFoundError:
        return []


def _normalize_target_url(raw: str) -> str:
    text = raw.strip()
    if not text:
        return text
    if not text.startswith(("http://", "https://", "file://", "ftp://")):
        return f"http://{text}"
    return text


def _domain_key(url: str) -> str:
    parsed = urlparse(url)
    return (parsed.hostname or url).lower()


async def _post_scanner(payload: dict[str, Any], timeout_s: float) -> dict[str, Any]:
    """Call isolated scanner service over internal HTTP."""
    url = f"{settings.scanner_url.rstrip('/')}/internal/scan"
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        return resp.json()


def to_scan_out(scan: WebsiteScan, complaint_ref: Optional[str] = None) -> WebsiteScanOut:
    return WebsiteScanOut(
        id=scan.id,
        complaint_id=scan.complaint_id,
        complaint_ref=complaint_ref,
        indicator_id=scan.indicator_id,
        original_url=scan.original_url,
        final_url=scan.final_url,
        protocol=scan.protocol,
        redirect_chain=list(scan.redirect_chain or []),
        http_status=scan.http_status,
        scanned_at=scan.scanned_at,
        page_title=scan.page_title,
        visible_text=scan.visible_text,
        meta_tags=dict(scan.meta_tags or {}),
        screenshot_path=scan.screenshot_path,
        screenshot_sha256=scan.screenshot_sha256,
        html_snapshot_path=scan.html_snapshot_path,
        html_sha256=scan.html_sha256,
        login_elements=dict(scan.login_elements or {}),
        registration_elements=dict(scan.registration_elements or {}),
        payment_elements=dict(scan.payment_elements or {}),
        contact_info=dict(scan.contact_info or {}),
        suspicious_claims=list(scan.suspicious_claims or []),
        failure_reason=scan.failure_reason,
        failure_detail=scan.failure_detail,
        has_screenshot=bool(scan.screenshot_path and Path(scan.screenshot_path).exists()),
    )


async def run_scans(
    db: AsyncSession,
    *,
    req: ScanRequest,
    actor: ActorContext,
) -> ScanBatchResponse:
    """Resolve target URLs/indicators, enforce per-domain locks/rate limits, scan passively, and store evidence."""
    targets: list[tuple[str, Optional[int], Optional[int]]] = []  # (url, complaint_id, indicator_id)
    seen_targets: set[tuple[str, Optional[int]]] = set()

    for raw_url in req.urls:
        norm = _normalize_target_url(raw_url)
        if norm and (norm, None) not in seen_targets:
            seen_targets.add((norm, None))
            targets.append((norm, None, None))

    if req.indicator_ids:
        inds = (
            await db.execute(
                select(Indicator).where(Indicator.id.in_(req.indicator_ids))
            )
        ).scalars().all()
        for ind in inds:
            if ind.indicator_type in {"url", "domain"}:
                norm = _normalize_target_url(ind.normalized_value)
                if (norm, ind.complaint_id) not in seen_targets:
                    seen_targets.add((norm, ind.complaint_id))
                    targets.append((norm, ind.complaint_id, ind.id))

    if req.complaint_ids or req.scan_all_selected_indicators:
        stmt = select(Indicator).where(Indicator.indicator_type.in_(["url", "domain"]))
        if req.complaint_ids:
            stmt = stmt.where(Indicator.complaint_id.in_(req.complaint_ids))
        inds = list((await db.execute(stmt.order_by(Indicator.id.asc()))).scalars().all())
        # Prefer explicit URL over standalone domain when both exist for the same host in a complaint
        comp_hosts_with_url: set[tuple[int, str]] = set()
        for ind in inds:
            if ind.indicator_type == "url":
                host = (urlparse(_normalize_target_url(ind.normalized_value)).hostname or "").lower()
                comp_hosts_with_url.add((ind.complaint_id, host))
        for ind in inds:
            norm = _normalize_target_url(ind.normalized_value)
            host = (urlparse(norm).hostname or "").lower()
            if ind.indicator_type == "domain" and (ind.complaint_id, host) in comp_hosts_with_url:
                continue
            if (norm, ind.complaint_id) not in seen_targets:
                seen_targets.add((norm, ind.complaint_id))
                targets.append((norm, ind.complaint_id, ind.id))

    if not targets:
        return ScanBatchResponse(scanned_count=0, succeeded_count=0, failed_count=0, scans=[])

    scan_cfg = _load_scan_config()
    limits = scan_cfg.get("limits", {}) or {}
    allow_external = bool(scan_cfg.get("allow_external_scan", False))
    allowed_hosts = [str(h) for h in (scan_cfg.get("allowed_hosts", []) or [])]
    claims = _load_suspicious_claims()

    timeout_ms = int(limits.get("page_timeout_ms", 6000))
    max_redirects = int(limits.get("max_redirects", 10))
    max_page_bytes = int(limits.get("max_page_bytes", 2_097_152))
    max_text_length = int(limits.get("max_text_length", 8000))
    min_interval = float(limits.get("min_domain_interval_seconds", 1.0))
    user_agent = str(
        limits.get(
            "user_agent",
            "CYBERTRACE-PassiveScanner/1.0 (+TN-Police-Hackathon-2026; passive-read-only)",
        )
    )

    screenshots_dir = settings.evidence_path / "screenshots"
    html_dir = settings.evidence_path / "html"
    screenshots_dir.mkdir(parents=True, exist_ok=True)
    html_dir.mkdir(parents=True, exist_ok=True)

    comp_ids = [cid for _, cid, _ in targets if cid is not None]
    comp_ref_map: dict[int, str] = {}
    if comp_ids:
        rows = (
            await db.execute(select(Complaint.id, Complaint.complaint_ref).where(Complaint.id.in_(comp_ids)))
        ).all()
        comp_ref_map = {cid: ref for cid, ref in rows}

    scans_out: list[WebsiteScanOut] = []
    succeeded = 0
    failed = 0

    for target_url, comp_id, ind_id in targets:
        dom_key = _domain_key(target_url)
        async with _domain_locks[dom_key]:
            elapsed = time.monotonic() - _domain_last_scan.get(dom_key, 0.0)
            if elapsed < min_interval and _domain_last_scan.get(dom_key):
                await asyncio.sleep(min_interval - elapsed)

            scanner_payload = {
                "url": target_url,
                "timeout_ms": timeout_ms,
                "max_redirects": max_redirects,
                "max_page_bytes": max_page_bytes,
                "max_text_length": max_text_length,
                "user_agent": user_agent,
                "allow_external_scan": allow_external,
                "allowed_hosts": allowed_hosts,
                "suspicious_claims": claims,
            }

            try:
                raw_res = await _post_scanner(
                    scanner_payload,
                    timeout_s=float(settings.scanner_timeout_seconds) + (timeout_ms / 1000.0),
                )
            except (httpx.RequestError, httpx.HTTPStatusError) as exc:
                raw_res = {
                    "original_url": target_url,
                    "final_url": None,
                    "protocol": (urlparse(target_url).scheme or "http").lower(),
                    "redirect_chain": [],
                    "http_status": None,
                    "scanned_at": datetime.now(timezone.utc).isoformat(),
                    "page_title": None,
                    "visible_text": None,
                    "meta_tags": {},
                    "screenshot_b64": None,
                    "html_b64": None,
                    "login_elements": {},
                    "registration_elements": {},
                    "payment_elements": {},
                    "contact_info": {},
                    "suspicious_claims": [],
                    "failure_reason": "page_unavailable",
                    "failure_detail": f"Scanner service unreachable: {type(exc).__name__}",
                }
            finally:
                _domain_last_scan[dom_key] = time.monotonic()

        screenshot_path_str: Optional[str] = None
        screenshot_hash: Optional[str] = None
        html_path_str: Optional[str] = None
        html_hash: Optional[str] = None

        file_token = uuid.uuid4().hex[:12]
        if raw_res.get("screenshot_b64"):
            png_bytes = base64.b64decode(raw_res["screenshot_b64"])
            screenshot_hash = sha256_bytes(png_bytes)
            s_path = screenshots_dir / f"scan_{file_token}.png"
            s_path.write_bytes(png_bytes)
            screenshot_path_str = str(s_path)

        if raw_res.get("html_b64"):
            html_bytes = base64.b64decode(raw_res["html_b64"])
            html_hash = sha256_bytes(html_bytes)
            h_path = html_dir / f"scan_{file_token}.html"
            h_path.write_bytes(html_bytes)
            html_path_str = str(h_path)

        scanned_dt = datetime.now(timezone.utc)
        if raw_res.get("scanned_at"):
            try:
                scanned_dt = datetime.fromisoformat(str(raw_res["scanned_at"]))
            except ValueError:
                pass

        scan_row = WebsiteScan(
            complaint_id=comp_id,
            indicator_id=ind_id,
            original_url=str(raw_res.get("original_url") or target_url)[:512],
            final_url=(str(raw_res["final_url"])[:512] if raw_res.get("final_url") else None),
            protocol=str(raw_res.get("protocol") or "http")[:16],
            redirect_chain=list(raw_res.get("redirect_chain") or []),
            http_status=raw_res.get("http_status"),
            scanned_at=scanned_dt,
            page_title=(str(raw_res["page_title"])[:256] if raw_res.get("page_title") else None),
            visible_text=raw_res.get("visible_text"),
            meta_tags=dict(raw_res.get("meta_tags") or {}),
            html_snapshot_path=html_path_str,
            html_sha256=html_hash,
            screenshot_path=screenshot_path_str,
            screenshot_sha256=screenshot_hash,
            login_elements=dict(raw_res.get("login_elements") or {}),
            registration_elements=dict(raw_res.get("registration_elements") or {}),
            payment_elements=dict(raw_res.get("payment_elements") or {}),
            contact_info=dict(raw_res.get("contact_info") or {}),
            suspicious_claims=list(raw_res.get("suspicious_claims") or []),
            failure_reason=raw_res.get("failure_reason"),
            failure_detail=raw_res.get("failure_detail"),
        )
        db.add(scan_row)
        await db.flush()

        if screenshot_path_str and screenshot_hash:
            await append_evidence_record(
                db,
                complaint_id=comp_id,
                scan_id=scan_row.id,
                artifact_type="screenshot",
                file_path=screenshot_path_str,
                sha256=screenshot_hash,
                source_ref=f"scan:{scan_row.id}",
                metadata_json={"scan_id": scan_row.id, "url": scan_row.original_url},
            )
        if html_path_str and html_hash:
            await append_evidence_record(
                db,
                complaint_id=comp_id,
                scan_id=scan_row.id,
                artifact_type="html_snapshot",
                file_path=html_path_str,
                sha256=html_hash,
                source_ref=f"scan:{scan_row.id}",
                metadata_json={"scan_id": scan_row.id, "url": scan_row.original_url},
            )

        await record_audit(
            db,
            actor=actor.name,
            actor_role=actor.role,
            action="scan_website",
            entity_type="website_scan",
            entity_id=str(scan_row.id),
            details={
                "original_url": scan_row.original_url,
                "final_url": scan_row.final_url,
                "http_status": scan_row.http_status,
                "failure_reason": scan_row.failure_reason,
                "screenshot_sha256": screenshot_hash,
                "complaint_id": comp_id,
            },
        )

        if scan_row.failure_reason:
            failed += 1
        else:
            succeeded += 1

        scans_out.append(
            to_scan_out(
                scan_row,
                complaint_ref=comp_ref_map.get(comp_id) if comp_id else None,
            )
        )

    await db.commit()
    return ScanBatchResponse(
        scanned_count=len(scans_out),
        succeeded_count=succeeded,
        failed_count=failed,
        scans=scans_out,
    )


async def verify_scan_integrity(
    db: AsyncSession,
    *,
    scan: WebsiteScan,
    actor: ActorContext,
) -> VerifyIntegrityResponse:
    """Recompute SHA-256 hashes of stored screenshot and HTML artifacts and flag mismatches."""
    checks: list[IntegrityArtifactCheck] = []

    if scan.screenshot_path and scan.screenshot_sha256:
        ok, actual = verify_file_sha256(Path(scan.screenshot_path), scan.screenshot_sha256)
        status = "match" if ok else ("missing" if actual is None else "mismatch")
        checks.append(
            IntegrityArtifactCheck(
                artifact_type="screenshot",
                file_path=scan.screenshot_path,
                expected_sha256=scan.screenshot_sha256,
                actual_sha256=actual,
                status=status,
            )
        )

    if scan.html_snapshot_path and scan.html_sha256:
        ok, actual = verify_file_sha256(Path(scan.html_snapshot_path), scan.html_sha256)
        status = "match" if ok else ("missing" if actual is None else "mismatch")
        checks.append(
            IntegrityArtifactCheck(
                artifact_type="html_snapshot",
                file_path=scan.html_snapshot_path,
                expected_sha256=scan.html_sha256,
                actual_sha256=actual,
                status=status,
            )
        )

    if not checks:
        overall = "no_artifacts"
    elif any(c.status == "mismatch" for c in checks):
        overall = "mismatch"
    elif any(c.status == "missing" for c in checks):
        overall = "missing"
    else:
        overall = "verified"

    await record_audit(
        db,
        actor=actor.name,
        actor_role=actor.role,
        action="verify_scan_integrity",
        entity_type="website_scan",
        entity_id=str(scan.id),
        details={
            "overall_status": overall,
            "artifacts": [c.model_dump() for c in checks],
        },
    )
    await db.commit()

    return VerifyIntegrityResponse(
        scan_id=scan.id,
        overall_status=overall,
        checked_at=datetime.now(timezone.utc),
        artifacts=checks,
    )
