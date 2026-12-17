r"""End-to-end replay script for demo scenario TN-2026-001 (Modules 1 -> 8).

Usage (from repo root or backend/):
    cd backend
    $env:DATABASE_URL="sqlite+aiosqlite:///./cybertrace_local.db"
    .\.venv\Scripts\python.exe ..\scripts\demo_run.py
"""

import asyncio
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.core.actor import ActorContext  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.complaint import Complaint  # noqa: E402
from app.models.governance import RiskAssessment  # noqa: E402
from app.models.intelligence import WebsiteScan  # noqa: E402
from app.schemas.scans import ScanRequest  # noqa: E402
from app.schemas.verification import VerifyAssessmentRequest, VerifyFlagsRequest  # noqa: E402
from app.services.correlation import rebuild_correlations  # noqa: E402
from app.services.domain_intel import get_or_refresh_domain_intel  # noqa: E402
from app.services.evidence import verify_vault_chain  # noqa: E402
from app.services.extraction import analyze_complaints  # noqa: E402
from app.services.payments import analyze_scan_payment  # noqa: E402
from app.services.reports import (  # noqa: E402
    build_website_timeline,
    export_consolidated_records,
    generate_draft_notice,
)
from app.services.risk import assess_scan_risk  # noqa: E402
from app.services.scanner_client import run_scans  # noqa: E402
from app.services.verification import (  # noqa: E402
    apply_verification_decision,
    update_flag_confirmations,
)


async def main() -> None:
    analyst = ActorContext(name="Inspector Demo", role="analyst", authenticated=True)
    supervisor = ActorContext(name="DSP Supervisor", role="supervisor", authenticated=True)

    async with AsyncSessionLocal() as db:
        comp = (
            await db.execute(select(Complaint).where(Complaint.complaint_ref == "TN-2026-001"))
        ).scalar_one_or_none()
        if comp is None:
            raise RuntimeError("TN-2026-001 not found. Run backend/scripts/seed.py first.")
        print(f"[1/8] Complaint loaded: {comp.complaint_ref} (id={comp.id}, district={comp.district})")

        # 2. Extract indicators
        ext = await analyze_complaints(db, complaint_ids=[comp.id], analyze_all=False, use_llm=False, actor=analyst)
        print(f"[2/8] Extraction complete: {ext.model_dump()}")

        # 3. Correlate campaigns & infra
        corr = await rebuild_correlations(db, actor=analyst)
        print(f"[3/8] Correlation complete: {corr.model_dump()}")

        # 4. Passive website scan (uses existing scan if scanner service offline, else live local scan)
        scan = (
            await db.execute(
                select(WebsiteScan)
                .where(WebsiteScan.complaint_id == comp.id)
                .order_by(WebsiteScan.id.desc())
            )
        ).scalars().first()
        if scan is None or scan.failure_reason:
            batch = await run_scans(
                db,
                req=ScanRequest(urls=["http://invest-example.test"], complaint_ids=[comp.id]),
                actor=analyst,
            )
            if batch.scans:
                scan = (
                    await db.execute(select(WebsiteScan).where(WebsiteScan.id == batch.scans[0].id))
                ).scalar_one()
        print(f"[4/8] Website scan: id={scan.id}, url={scan.original_url}, status={scan.http_status}, sha256={str(scan.screenshot_sha256)[:16]}...")

        # 5. Domain & Payment intel + Risk assessment
        await get_or_refresh_domain_intel(db, "invest-example.test", force_refresh=False, actor=analyst)
        await analyze_scan_payment(db, scan=scan, actor=analyst)
        assess_out = await assess_scan_risk(db, scan=scan, use_llm=False, actor=analyst)
        print(
            f"[5/8] Risk Assessment: id={assess_out.id}, type={assess_out.ai_website_type}, "
            f"score={assess_out.red_flag_percentage}% ({assess_out.risk_level}), flags={assess_out.number_of_red_flags}"
        )

        # 6. Human Verification (Analyst confirms flags & decision -> Supervisor approves)
        triggered_ids = [r.id for r in assess_out.rules if r.triggered]
        await update_flag_confirmations(
            db,
            assessment_id=assess_out.id,
            payload=VerifyFlagsRequest(
                confirmed_flag_ids=triggered_ids,
                dismissed_flag_ids=[],
                remarks="Confirmed all triggered investment scam indicators on invest-example.test.",
            ),
            actor=analyst,
        )
        ver_state = await apply_verification_decision(
            db,
            assessment_id=assess_out.id,
            payload=VerifyAssessmentRequest(
                decision="Confirmed",
                remarks="Verified fake investment scheme targeting TN-2026-001 with sample@upi.",
            ),
            actor=analyst,
        )
        sup_state = await apply_verification_decision(
            db,
            assessment_id=assess_out.id,
            payload=VerifyAssessmentRequest(
                decision="ApproveNotice",
                remarks="Supervisor approved for draft Section 79(3)(b) notice.",
            ),
            actor=supervisor,
        )
        print(
            f"[6/8] Verification: decision={ver_state.decision}, verified_score={ver_state.verified_risk_percentage}%, "
            f"supervisor_approved={sup_state.supervisor_approved}"
        )

        # 7. Evidence Vault & Timeline & CSV Export
        vault = await verify_vault_chain(db)
        tl = await build_website_timeline(db, scan.id)
        csv_bytes, _, _ = await export_consolidated_records(
            db, fmt="csv", actor=supervisor, district=comp.district
        )
        export_out = settings.evidence_path / "demo_tn_2026_001_export.csv"
        export_out.write_bytes(csv_bytes)
        print(
            f"[7/8] Vault valid={vault['valid']} ({vault['checked_records']} records) | "
            f"Timeline events={len(tl['events'])} | CSV saved={export_out}"
        )

        # 8. Draft Section 79(3)(b) Notice PDF
        notice = await generate_draft_notice(
            db,
            assessment_id=assess_out.id,
            intermediary="Example Domain Registrar & Hosting Pvt Ltd (Placeholder)",
            fmt="pdf",
            actor=supervisor,
        )
        print(
            f"[8/8] Draft Notice PDF: id={notice.id}, path={notice.file_path}, "
            f"sha256={notice.file_sha256[:16]}..., category={notice.verified_category}"
        )

        # Dump page 1 text if pypdf is installed, else print notice metadata + verified fields
        try:
            import pypdf  # type: ignore

            reader = pypdf.PdfReader(notice.file_path)
            print("\n--- DRAFT NOTICE PDF PAGE 1 TEXT ---")
            print(reader.pages[0].extract_text())
        except Exception:
            print("\n--- DRAFT NOTICE PDF GENERATED (pypdf not installed for text dump) ---")
            print(f"File: {notice.file_path} ({Path(notice.file_path).stat().st_size} bytes)")
            print(f"Banner: DRAFT - for officer review and legal vetting")
            print(f"Verified Category: {notice.verified_category}")
            print(f"Evidence SHA-256: {notice.evidence_sha256}")
            print(f"Confirmed Flags ({len(notice.confirmed_flags_json or [])}): {[f['id'] for f in (notice.confirmed_flags_json or [])]}")


if __name__ == "__main__":
    asyncio.run(main())
