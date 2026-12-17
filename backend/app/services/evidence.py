"""Module 8: Tamper-evident evidence vault with SHA-256 hash chain."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.integrity import verify_file_sha256
from app.models.governance import EvidenceRecord

GENESIS_HASH = "0" * 64


def compute_chain_hash(
    *,
    prev_hash: str,
    artifact_type: str,
    file_path: str,
    sha256: str,
    source_ref: str,
    metadata_json: Optional[dict[str, Any]],
) -> str:
    """Compute deterministic chain link hash binding record fields and previous hash."""
    payload = {
        "prev_hash": prev_hash,
        "artifact_type": artifact_type,
        "file_path": file_path,
        "sha256": sha256,
        "source_ref": source_ref,
        "metadata_json": metadata_json or {},
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def append_evidence_record(
    db: AsyncSession,
    *,
    complaint_id: Optional[int],
    scan_id: Optional[int],
    artifact_type: str,
    file_path: str,
    sha256: str,
    source_ref: Optional[str] = None,
    metadata_json: Optional[dict[str, Any]] = None,
) -> EvidenceRecord:
    """Append a new evidence record linked to the previous record's chain_hash."""
    last = (
        await db.execute(select(EvidenceRecord).order_by(EvidenceRecord.id.desc()).limit(1))
    ).scalar_one_or_none()
    prev_hash = (last.chain_hash if last and last.chain_hash else GENESIS_HASH)
    src = source_ref or (f"scan:{scan_id}" if scan_id is not None else "manual")
    chain_hash = compute_chain_hash(
        prev_hash=prev_hash,
        artifact_type=artifact_type,
        file_path=file_path,
        sha256=sha256,
        source_ref=src,
        metadata_json=metadata_json,
    )
    rec = EvidenceRecord(
        complaint_id=complaint_id,
        scan_id=scan_id,
        artifact_type=artifact_type,
        file_path=file_path,
        sha256=sha256,
        prev_hash=prev_hash,
        chain_hash=chain_hash,
        source_ref=src,
        metadata_json=metadata_json,
    )
    db.add(rec)
    await db.flush()
    return rec


async def verify_vault_chain(db: AsyncSession) -> dict[str, Any]:
    """Recompute every file SHA-256 and hash-chain link; report first broken link if tampered."""
    records = (
        await db.execute(select(EvidenceRecord).order_by(EvidenceRecord.id.asc()))
    ).scalars().all()

    checked = 0
    expected_prev = GENESIS_HASH
    first_break: Optional[dict[str, Any]] = None
    issues: list[dict[str, Any]] = []

    for rec in records:
        checked += 1
        # Legacy pre-chain rows (if any) without chain_hash are reported clearly
        if rec.chain_hash is None or rec.prev_hash is None:
            issue = {
                "evidence_id": rec.id,
                "reason": "missing_chain_hash",
                "detail": "Record lacks prev_hash/chain_hash fields.",
            }
            issues.append(issue)
            if first_break is None:
                first_break = issue
            continue

        if rec.prev_hash != expected_prev:
            issue = {
                "evidence_id": rec.id,
                "reason": "prev_hash_mismatch",
                "detail": f"Expected prev_hash {expected_prev[:12]}..., found {rec.prev_hash[:12]}...",
            }
            issues.append(issue)
            if first_break is None:
                first_break = issue

        recomputed_chain = compute_chain_hash(
            prev_hash=rec.prev_hash,
            artifact_type=rec.artifact_type,
            file_path=rec.file_path,
            sha256=rec.sha256,
            source_ref=rec.source_ref or "",
            metadata_json=rec.metadata_json,
        )
        if recomputed_chain != rec.chain_hash:
            issue = {
                "evidence_id": rec.id,
                "reason": "record_tampered",
                "detail": f"Chain hash mismatch for record #{rec.id}: stored {rec.chain_hash[:12]}..., recomputed {recomputed_chain[:12]}...",
            }
            issues.append(issue)
            if first_break is None:
                first_break = issue

        ok, actual_sha = verify_file_sha256(Path(rec.file_path), rec.sha256)
        if not ok:
            reason = "file_missing" if actual_sha is None else "file_hash_mismatch"
            detail = (
                f"Evidence file missing at {rec.file_path}"
                if actual_sha is None
                else f"File SHA-256 mismatch for record #{rec.id}: expected {rec.sha256[:12]}..., actual {actual_sha[:12]}..."
            )
            issue = {
                "evidence_id": rec.id,
                "reason": reason,
                "detail": detail,
            }
            issues.append(issue)
            if first_break is None:
                first_break = issue

        expected_prev = rec.chain_hash

    return {
        "valid": first_break is None,
        "total_records": len(records),
        "checked_records": checked,
        "first_broken_link": first_break,
        "issues": issues,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
