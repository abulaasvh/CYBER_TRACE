r"""One-time snapshot exporter for CYBERTRACE static Demo Mode.

Runs locally against the real backend services + mock-sites + isolated scanner,
seeds 200 synthetic TN complaints, executes the full pipeline (extract, correlate,
scan, domain/payment intel, risk assessment, timelines, exports, draft notice),
optimizes screenshots, and writes static JSON/assets to frontend/public/demo-data/.

Usage (from repo root or backend/):
    cd backend
    $env:DATABASE_URL="sqlite+aiosqlite:///./cybertrace_snapshot.db"
    $env:DATA_DIR="../data"
    $env:EVIDENCE_DIR="../evidence_data"
    $env:CONFIG_DIR="../config"
    $env:SCANNER_URL="http://127.0.0.1:8001"
    .\.venv\Scripts\python.exe ..\scripts\export_demo_snapshot.py
"""

import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.core.actor import ActorContext  # noqa: E402
from app.core.database import AsyncSessionLocal, engine  # noqa: E402
from app.models import Base  # noqa: E402
from app.models.complaint import Complaint, Indicator  # noqa: E402
from app.models.governance import EvidenceRecord, RiskAssessment, Verification  # noqa: E402
from app.models.intelligence import Campaign, WebsiteScan  # noqa: E402
from app.schemas.scans import ScanRequest  # noqa: E402
from app.schemas.verification import VerifyAssessmentRequest, VerifyFlagsRequest  # noqa: E402
from app.services.config_loader import load_yaml_config  # noqa: E402
from app.services.correlation import (  # noqa: E402
    compute_lookalikes,
    get_graph_view,
    get_related_complaints,
    lookup_domain_status,
    rebuild_correlations,
)
from app.services.domain_intel import (  # noqa: E402
    evaluate_blacklist_status,
    get_domain_history,
    get_or_refresh_domain_intel,
)
from app.services.evidence import GENESIS_HASH, compute_chain_hash, verify_vault_chain  # noqa: E402
from app.services.extraction import analyze_complaints  # noqa: E402
from app.services.infra_correlation import build_infrastructure_clusters  # noqa: E402
from app.services.payments import analyze_scan_payment  # noqa: E402
from app.services.reports import (  # noqa: E402
    build_website_timeline,
    export_consolidated_records,
    generate_draft_notice,
)
from app.services.risk import assess_scan_risk, build_consolidated_records  # noqa: E402
from app.services.scanner_client import run_scans, to_scan_out  # noqa: E402
from app.services.verification import (  # noqa: E402
    apply_verification_decision,
    update_flag_confirmations,
)

OUT_DIR = ROOT / "frontend" / "public" / "demo-data"
SHOTS_DIR = OUT_DIR / "screenshots"
EXPORTS_DIR = OUT_DIR / "exports"
NOTICES_DIR = OUT_DIR / "notices"

DEMO_SITES = [
    ("http://invest-example.test", 1),
    ("http://invest-examples.test", None),
    ("http://icici-verify-secure.test", None),
    ("http://quickjobs-hiring.test", None),
    ("http://mega-deals-shop.test", None),
    ("http://shortlink.test", None),
    ("http://protected-site.test", None),
    ("http://slow-site.test", None),
    ("http://city-library.test", None),
    ("http://fresh-crypto-bonus.test", None),
    ("http://new-bakery-orders.test", None),
]


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, default=str, indent=2), encoding="utf-8")


def _optimize_png(src: Path, dst: Path, max_width: int = 1024) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        if img.width > max_width:
            ratio = max_width / float(img.width)
            img = img.resize((max_width, int(img.height * ratio)), Image.Resampling.LANCZOS)
        # Quantize to 128 colors for compact static bundle while staying sharp for UI text
        quantized = img.convert("RGB").quantize(colors=128, method=Image.Quantize.MEDIANCUT)
        quantized.save(dst, format="PNG", optimize=True)
    return hashlib.sha256(dst.read_bytes()).hexdigest()


async def _reset_and_seed() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    # Import and run the real seed script
    sys.path.insert(0, str(BACKEND_DIR / "scripts"))
    import seed as seed_mod  # type: ignore

    await seed_mod.seed_database()


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    NOTICES_DIR.mkdir(parents=True, exist_ok=True)

    print("[1/8] Resetting and seeding synthetic TN dataset...")
    await _reset_and_seed()

    analyst = ActorContext(name="Inspector Demo", role="analyst", authenticated=True)
    supervisor = ActorContext(name="DSP Supervisor", role="supervisor", authenticated=True)

    async with AsyncSessionLocal() as db:
        print("[2/8] Probing local Ollama & running indicator extraction on all 200 complaints...")
        ollama_up = False
        try:
            import httpx
            r_ol = httpx.get("http://127.0.0.1:11434/api/tags", timeout=1.0)
            ollama_up = r_ol.status_code == 200
        except Exception:
            ollama_up = False

        ext_res = await analyze_complaints(
            db, complaint_ids=[], analyze_all=True, use_llm=ollama_up, actor=analyst
        )
        extraction_llm_used = not ext_res.fallback_used
        extraction_layers = ["regex", "spacy"] + (["llm"] if extraction_llm_used else [])
        print(
            f"      Extracted {ext_res.total_indicators} indicators | "
            f"layers={extraction_layers} | fallback={ext_res.fallback_used}"
        )

        print("[3/8] Running campaign correlation & look-alike detection...")
        corr_res = await rebuild_correlations(db, actor=analyst)
        lookalikes_res = await compute_lookalikes(db)
        print(
            f"      Campaigns={corr_res.campaign_count}, Edges={corr_res.edge_count}, "
            f"Lookalikes={corr_res.lookalike_count}"
        )

        print("[4/8] Scanning 11 local .test sites via isolated scanner...")
        comp_1 = (
            await db.execute(select(Complaint).where(Complaint.complaint_ref == "TN-2026-001"))
        ).scalar_one()

        scans: list[WebsiteScan] = []
        for url, cid in DEMO_SITES:
            target_cid = comp_1.id if cid == 1 else None
            batch = await run_scans(
                db,
                req=ScanRequest(urls=[url], complaint_ids=[target_cid] if target_cid else []),
                actor=analyst,
            )
            for s_out in batch.scans:
                s_row = (
                    await db.execute(select(WebsiteScan).where(WebsiteScan.id == s_out.id))
                ).scalar_one()
                if s_row.original_url.rstrip("/") == url.rstrip("/"):
                    scans.append(s_row)

        # Optimize screenshots into demo-data/screenshots and align SHA-256 + hash chain
        for s in scans:
            if s.screenshot_path and Path(s.screenshot_path).exists():
                dst_png = SHOTS_DIR / f"scan_{s.id}.png"
                new_sha = _optimize_png(Path(s.screenshot_path), dst_png)
                s.screenshot_path = str(dst_png)
                s.screenshot_sha256 = new_sha
                # Update matching EvidenceRecord
                ev_rows = (
                    await db.execute(
                        select(EvidenceRecord).where(
                            EvidenceRecord.scan_id == s.id,
                            EvidenceRecord.artifact_type == "screenshot",
                        )
                    )
                ).scalars().all()
                for ev in ev_rows:
                    ev.file_path = str(dst_png)
                    ev.sha256 = new_sha

        # Recompute clean hash chain across all EvidenceRecord rows
        all_ev = (
            await db.execute(select(EvidenceRecord).order_by(EvidenceRecord.id.asc()))
        ).scalars().all()
        prev = GENESIS_HASH
        for ev in all_ev:
            ev.prev_hash = prev
            ev.chain_hash = compute_chain_hash(
                prev_hash=prev,
                artifact_type=ev.artifact_type,
                file_path=ev.file_path,
                sha256=ev.sha256,
                source_ref=ev.source_ref or "",
                metadata_json=ev.metadata_json,
            )
            prev = ev.chain_hash
        await db.commit()

        print("[5/8] Running domain intelligence, blacklist, payment analysis, and infra correlation...")
        from urllib.parse import urlparse

        scanned_domains = sorted(
            {(urlparse(s.final_url or s.original_url).hostname or "").lower() for s in scans if (s.final_url or s.original_url)}
        )
        # Also include fixture domains
        fixtures_path = ROOT / "data" / "intel_fixtures.json"
        if fixtures_path.exists():
            fx = json.loads(fixtures_path.read_text(encoding="utf-8"))
            all_domains = sorted(set(scanned_domains) | set(fx.get("domains", {}).keys()))
        else:
            all_domains = scanned_domains

        domain_intel_map: dict[str, Any] = {}
        blacklist_map: dict[str, Any] = {}
        domain_history_map: dict[str, Any] = {}
        domain_status_map: dict[str, Any] = {}
        for dom in all_domains:
            intel = await get_or_refresh_domain_intel(db, dom, force_refresh=False, actor=analyst)
            bl = await evaluate_blacklist_status(db, dom)
            hist = await get_domain_history(db, dom)
            st = await lookup_domain_status(db, dom)
            domain_intel_map[dom] = intel.model_dump()
            blacklist_map[dom] = bl.model_dump()
            domain_history_map[dom] = hist.model_dump()
            domain_status_map[dom] = st.model_dump()

        payment_map: dict[int, Any] = {}
        for s in scans:
            pay = await analyze_scan_payment(db, scan=s, actor=analyst)
            payment_map[s.id] = pay.model_dump()

        infra_clusters = await build_infrastructure_clusters(db, actor=analyst)

        print("[6/8] Running risk engine & dual classifier on all scanned sites...")
        assessments_out = []
        classifier_llm_used = False
        for s in scans:
            a = await assess_scan_risk(db, scan=s, use_llm=ollama_up, actor=analyst)
            if not a.llm_fallback_used:
                classifier_llm_used = True
            assessments_out.append(a.model_dump())

        consolidated_before = await build_consolidated_records(db)
        vault_check = await verify_vault_chain(db)

        timelines_by_scan: dict[int, Any] = {}
        for s in scans:
            timelines_by_scan[s.id] = await build_website_timeline(db, s.id)

        print("[7/8] Exporting sample CSV/XLSX and generating sample Draft Section 79(3)(b) PDF...")
        csv_bytes, _, _ = await export_consolidated_records(db, fmt="csv", actor=supervisor)
        xlsx_bytes, _, _ = await export_consolidated_records(db, fmt="xlsx", actor=supervisor)
        (EXPORTS_DIR / "cybertrace_consolidated_records.csv").write_bytes(csv_bytes)
        (EXPORTS_DIR / "cybertrace_consolidated_records.xlsx").write_bytes(xlsx_bytes)

        # Temporarily verify + approve TN-2026-001's assessment to generate the sample PDF, then revert DB snapshot JSON to Pending
        tn_assess = (
            await db.execute(
                select(RiskAssessment)
                .where(RiskAssessment.domain == "invest-example.test")
                .order_by(RiskAssessment.id.desc())
            )
        ).scalars().first()
        sample_notice_meta = None
        if tn_assess:
            triggered_ids = [
                str(r.get("id"))
                for r in (tn_assess.triggered_rules or [])
                if isinstance(r, dict) and r.get("triggered")
            ]
            await update_flag_confirmations(
                db,
                assessment_id=tn_assess.id,
                payload=VerifyFlagsRequest(
                    confirmed_flag_ids=triggered_ids,
                    dismissed_flag_ids=[],
                    remarks="Confirmed triggered red flags for sample TN-2026-001 draft notice.",
                ),
                actor=analyst,
            )
            await apply_verification_decision(
                db,
                assessment_id=tn_assess.id,
                payload=VerifyAssessmentRequest(
                    decision="Confirmed",
                    remarks="Verified fake investment scheme for TN-2026-001.",
                ),
                actor=analyst,
            )
            await apply_verification_decision(
                db,
                assessment_id=tn_assess.id,
                payload=VerifyAssessmentRequest(
                    decision="ApproveNotice",
                    remarks="Supervisor approved sample draft notice.",
                ),
                actor=supervisor,
            )
            notice = await generate_draft_notice(
                db,
                assessment_id=tn_assess.id,
                intermediary="Example Domain Registrar & Hosting Pvt Ltd (Placeholder)",
                fmt="pdf",
                actor=supervisor,
            )
            dst_pdf = NOTICES_DIR / "sample_draft_notice.pdf"
            dst_pdf.write_bytes(Path(notice.file_path).read_bytes())
            sample_notice_meta = {
                "id": notice.id,
                "assessment_id": notice.assessment_id,
                "domain": notice.domain,
                "verified_category": notice.verified_category,
                "intermediary": notice.intermediary,
                "format": "pdf",
                "file_sha256": notice.file_sha256,
                "evidence_sha256": notice.evidence_sha256,
                "confirmed_flags_json": notice.confirmed_flags_json,
                "generated_by": notice.generated_by,
                "created_at": notice.created_at.isoformat(),
            }

        print("[8/8] Writing JSON snapshots to frontend/public/demo-data/...")
        complaints_rows = (
            await db.execute(select(Complaint).order_by(Complaint.id.asc()))
        ).scalars().all()
        complaints_json = [
            {
                "id": c.id,
                "complaint_ref": c.complaint_ref,
                "district": c.district,
                "category_reported": c.category_reported,
                "sub_category": c.sub_category,
                "crime_additional_info": c.crime_additional_info,
                "complainant_alias": c.complainant_alias,
                "amount_lost": c.amount_lost,
                "incident_date": c.incident_date,
                "status": c.status,
                "extraction_mode": c.extraction_mode,
                "created_at": c.created_at.isoformat(),
            }
            for c in complaints_rows
        ]

        inds_rows = (
            await db.execute(select(Indicator).order_by(Indicator.id.asc()))
        ).scalars().all()
        comp_ref_map = {c.id: c.complaint_ref for c in complaints_rows}
        indicators_json = [
            {
                "id": ind.id,
                "complaint_id": ind.complaint_id,
                "complaint_ref": comp_ref_map.get(ind.complaint_id),
                "indicator_type": ind.indicator_type,
                "value": ind.value,
                "normalized_value": ind.normalized_value,
                "source": ind.source,
                "sources": ind.sources or [ind.source],
                "confidence": ind.confidence,
                "context_note": ind.context_note,
                "offsets": ind.offsets or [],
                "created_at": ind.created_at.isoformat(),
            }
            for ind in inds_rows
        ]

        graph_res = await get_graph_view(db)
        camps_rows = (
            await db.execute(
                select(Campaign).where(Campaign.cluster_kind == "complaint_campaign").order_by(Campaign.id.asc())
            )
        ).scalars().all()
        campaigns_json = [
            {
                "id": c.id,
                "name": c.name,
                "summary": c.summary,
                "cluster_score": c.cluster_score,
                "indicator_count": c.indicator_count,
                "complaint_count": c.complaint_count,
                "districts": list(c.districts or []),
                "member_complaint_ids": list(c.member_complaint_ids or []),
                "member_complaint_refs": (c.shared_attributes or {}).get("member_complaint_refs", []),
                "shared_indicators": list(c.shared_indicators or []),
                "created_at": c.created_at.isoformat(),
            }
            for c in camps_rows
        ]

        related_map: dict[int, Any] = {}
        for c in complaints_rows[:20]:
            rel = await get_related_complaints(db, c.id)
            related_map[c.id] = rel.model_dump()

        scans_json = [to_scan_out(s, comp_ref_map.get(s.complaint_id) if s.complaint_id else None).model_dump() for s in scans]

        ev_json = [
            {
                "id": ev.id,
                "complaint_id": ev.complaint_id,
                "scan_id": ev.scan_id,
                "artifact_type": ev.artifact_type,
                "file_path": f"/demo-data/screenshots/scan_{ev.scan_id}.png" if ev.artifact_type == "screenshot" and ev.scan_id else ev.file_path,
                "sha256": ev.sha256,
                "prev_hash": ev.prev_hash,
                "chain_hash": ev.chain_hash,
                "source_ref": ev.source_ref,
                "metadata_json": ev.metadata_json,
                "created_at": ev.created_at.isoformat(),
            }
            for ev in all_ev
        ]

        risk_rules_cfg = load_yaml_config("risk_rules.yaml")

        # Include clustering evaluation metrics if available
        eval_summary: dict[str, Any] = {}
        try:
            import evaluate_clustering as ec  # type: ignore
            import evaluate_hard_mode as ehm  # type: ignore

            eval_summary["easy_mode"] = await ec.evaluate()
            eval_summary["hard_mode"] = await ehm.evaluate()
        except Exception as exc:
            eval_summary["note"] = f"Evaluation skipped during export: {type(exc).__name__}"

        _write_json(OUT_DIR / "complaints.json", complaints_json)
        _write_json(OUT_DIR / "indicators.json", indicators_json)
        _write_json(OUT_DIR / "campaigns.json", {"campaigns": campaigns_json, "total": len(campaigns_json)})
        _write_json(OUT_DIR / "graph.json", graph_res.model_dump())
        _write_json(
            OUT_DIR / "lookalikes.json",
            {"matches": [m.model_dump() for m in lookalikes_res], "total": len(lookalikes_res)},
        )
        _write_json(OUT_DIR / "related_complaints.json", related_map)
        _write_json(OUT_DIR / "scans.json", {"scans": scans_json, "total": len(scans_json)})
        _write_json(OUT_DIR / "domain_intel.json", domain_intel_map)
        _write_json(OUT_DIR / "blacklist.json", blacklist_map)
        _write_json(OUT_DIR / "domain_history.json", domain_history_map)
        _write_json(OUT_DIR / "domain_status.json", domain_status_map)
        _write_json(OUT_DIR / "payments.json", payment_map)
        _write_json(OUT_DIR / "infrastructure_clusters.json", infra_clusters.model_dump())
        _write_json(OUT_DIR / "assessments.json", {"assessments": assessments_out, "total": len(assessments_out)})
        _write_json(
            OUT_DIR / "consolidated_records.json",
            {"records": [r.model_dump() for r in consolidated_before], "total": len(consolidated_before)},
        )
        _write_json(OUT_DIR / "risk_rules.json", risk_rules_cfg)
        _write_json(OUT_DIR / "evidence.json", ev_json)
        _write_json(OUT_DIR / "vault_check.json", vault_check)
        _write_json(OUT_DIR / "timelines.json", timelines_by_scan)
        _write_json(OUT_DIR / "sample_notice.json", sample_notice_meta)
        _write_json(
            OUT_DIR / "snapshot_meta.json",
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "synthetic_data_only": True,
                "extraction_layers_used": extraction_layers,
                "extraction_fallback_used": ext_res.fallback_used,
                "extraction_fallback_reason": ext_res.fallback_reason,
                "classifier_llm_used": classifier_llm_used,
                "classifier_mode": "llm_plus_rules" if classifier_llm_used else "rule_based_fallback",
                "counts": {
                    "complaints": len(complaints_json),
                    "indicators": len(indicators_json),
                    "campaigns": len(campaigns_json),
                    "scans": len(scans_json),
                    "assessments": len(assessments_out),
                    "evidence_records": len(ev_json),
                    "screenshots": len(list(SHOTS_DIR.glob("*.png"))),
                },
                "clustering_evaluation": eval_summary,
            },
        )
        print("Snapshot export complete:", OUT_DIR)


if __name__ == "__main__":
    asyncio.run(main())
