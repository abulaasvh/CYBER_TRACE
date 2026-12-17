"""Tests for Module 7 (Human Verification) and Module 8 (Evidence Vault, Timeline, Exports, Notices)."""

import io
from pathlib import Path

import openpyxl
import pytest
from sqlalchemy import select

from app.core.integrity import sha256_bytes
from app.models.complaint import Complaint
from app.models.governance import AuditLog, EvidenceRecord, RiskAssessment
from app.models.intelligence import WebsiteScan
from app.services.evidence import append_evidence_record, verify_vault_chain


async def _seed_assessment_with_artifacts(db_session, tmp_path: Path):
    shot = tmp_path / "shot.png"
    shot_bytes = b"fake-png-bytes-for-test"
    shot.write_bytes(shot_bytes)
    shot_sha = sha256_bytes(shot_bytes)

    html = tmp_path / "page.html"
    html_bytes = b"<html><body><h1>Invest Now 300%</h1></body></html>"
    html.write_bytes(html_bytes)
    html_sha = sha256_bytes(html_bytes)

    comp = Complaint(
        complaint_ref="TN-TEST-001",
        district="Chennai",
        category_reported="Online Investment Fraud",
        crime_additional_info="Invest at https://invest-example.test and pay sample@upi",
        incident_date="2026-02-01",
    )
    db_session.add(comp)
    await db_session.flush()

    scan = WebsiteScan(
        complaint_id=comp.id,
        original_url="http://invest-example.test",
        final_url="http://invest-example.test/",
        protocol="http",
        redirect_chain=[],
        http_status=200,
        page_title="Invest Example",
        visible_text="Guaranteed 300% returns",
        screenshot_path=str(shot),
        screenshot_sha256=shot_sha,
        html_snapshot_path=str(html),
        html_sha256=html_sha,
    )
    db_session.add(scan)
    await db_session.flush()

    ev1 = await append_evidence_record(
        db_session,
        complaint_id=comp.id,
        scan_id=scan.id,
        artifact_type="screenshot",
        file_path=str(shot),
        sha256=shot_sha,
        source_ref=f"scan:{scan.id}",
        metadata_json={"scan_id": scan.id},
    )
    ev2 = await append_evidence_record(
        db_session,
        complaint_id=comp.id,
        scan_id=scan.id,
        artifact_type="html_snapshot",
        file_path=str(html),
        sha256=html_sha,
        source_ref=f"scan:{scan.id}",
        metadata_json={"scan_id": scan.id},
    )

    assess = RiskAssessment(
        scan_id=scan.id,
        complaint_id=comp.id,
        domain="invest-example.test",
        red_flag_count=3,
        applicable_count=4,
        score_percentage=75.0,
        risk_level="Critical",
        applicable_weight=40.0,
        triggered_weight=30.0,
        triggered_rules=[
            {
                "id": "r_unrealistic",
                "category": "content",
                "description": "Unrealistic returns promised",
                "weight": 10.0,
                "applicable": True,
                "triggered": True,
                "reason": "Matched 300% returns",
                "evidence_ref": f"scan:{scan.id}",
            },
            {
                "id": "r_upi",
                "category": "payment",
                "description": "Suspicious UPI payment",
                "weight": 10.0,
                "applicable": True,
                "triggered": True,
                "reason": "Repeated UPI sample@upi",
                "evidence_ref": f"scan:{scan.id}",
            },
            {
                "id": "r_new_domain",
                "category": "domain_infrastructure",
                "description": "Newly registered domain",
                "weight": 10.0,
                "applicable": True,
                "triggered": True,
                "reason": "Age 10 days",
                "evidence_ref": "intel:invest-example.test",
            },
            {
                "id": "r_ssl",
                "category": "domain_infrastructure",
                "description": "Invalid SSL",
                "weight": 10.0,
                "applicable": True,
                "triggered": False,
                "reason": "SSL ok",
                "evidence_ref": "intel:invest-example.test",
            },
        ],
        rule_based_type="Fake Investment",
        rule_based_confidence=0.88,
        ai_website_type="Fake Investment",
        ai_confidence=0.88,
        recommended_action="Notice",
        verification_status="Pending",
    )
    db_session.add(assess)
    await db_session.commit()
    await db_session.refresh(assess)
    return comp, scan, assess, ev1, ev2, shot


@pytest.mark.asyncio
async def test_verification_remarks_required_and_flag_dismissal(client, db_session, tmp_path):
    _, _, assess, _, _, _ = await _seed_assessment_with_artifacts(db_session, tmp_path)
    analyst_headers = {"X-Actor-Name": "Inspector A", "X-Actor-Role": "analyst"}

    # Missing remarks must fail for Rejected, Modified, False Positive
    for dec in ("Rejected", "Modified", "False Positive"):
        r = await client.post(
            f"/verify/{assess.id}",
            json={"decision": dec, "final_category": "Benign", "remarks": "short"},
            headers=analyst_headers,
        )
        assert r.status_code == 400, f"Expected 400 for {dec} with short remarks"

    # Dismiss one flag -> verified score drops from 75.0% (30/40) to 50.0% (20/40), AI stays 75.0%
    r_flags = await client.post(
        f"/verify/{assess.id}/flags",
        json={
            "confirmed_flag_ids": ["r_unrealistic", "r_upi"],
            "dismissed_flag_ids": ["r_new_domain"],
            "remarks": "Domain age was benign in test check",
        },
        headers=analyst_headers,
    )
    assert r_flags.status_code == 200
    body = r_flags.json()
    assert body["ai_risk_percentage"] == 75.0
    assert body["verified_risk_percentage"] == 50.0
    assert body["dismissed_flag_ids"] == ["r_new_domain"]
    assert set(body["confirmed_flag_ids"]) == {"r_unrealistic", "r_upi"}

    # Confirm decision -> AI output never overwritten
    r_conf = await client.post(
        f"/verify/{assess.id}",
        json={"decision": "Confirmed", "remarks": "Confirmed fake investment pattern."},
        headers=analyst_headers,
    )
    assert r_conf.status_code == 200
    assert r_conf.json()["decision"] == "Confirmed"
    assert r_conf.json()["final_category"] == "Fake Investment"

    db_assess = (await db_session.execute(select(RiskAssessment).where(RiskAssessment.id == assess.id))).scalar_one()
    assert db_assess.score_percentage == 75.0
    assert db_assess.ai_website_type == "Fake Investment"

    # History recorded
    hist = await client.get(f"/verifications/{assess.id}/history")
    assert hist.status_code == 200
    assert len(hist.json()) == 2


@pytest.mark.asyncio
async def test_notice_gating_and_roles(client, db_session, tmp_path):
    _, _, assess, _, _, _ = await _seed_assessment_with_artifacts(db_session, tmp_path)
    analyst_headers = {"X-Actor-Name": "Inspector A", "X-Actor-Role": "analyst"}
    sup_headers = {"X-Actor-Name": "DSP Sup", "X-Actor-Role": "supervisor"}

    # Analyst cannot generate notices (403)
    r_an = await client.post(f"/notice/{assess.id}", json={"intermediary": "Test Host"}, headers=analyst_headers)
    assert r_an.status_code == 403

    # Supervisor blocked on Pending (400)
    r_pending = await client.post(f"/notice/{assess.id}", json={"intermediary": "Test Host"}, headers=sup_headers)
    assert r_pending.status_code == 400

    # Blocked on Rejected, False Positive, Needs Examination
    for dec in ("Rejected", "False Positive", "Needs Examination"):
        await client.post(
            f"/verify/{assess.id}",
            json={"decision": dec, "remarks": "Needs further review before any notice."},
            headers=analyst_headers,
        )
        r_blk = await client.post(f"/notice/{assess.id}", json={"intermediary": "Test Host"}, headers=sup_headers)
        assert r_blk.status_code == 400, f"Expected notice blocked for {dec}"

    # Analyst modifies & dismisses one flag -> still blocked without supervisor approval
    await client.post(
        f"/verify/{assess.id}/flags",
        json={"confirmed_flag_ids": ["r_unrealistic"], "dismissed_flag_ids": ["r_upi", "r_new_domain"]},
        headers=analyst_headers,
    )
    await client.post(
        f"/verify/{assess.id}",
        json={"decision": "Modified", "final_category": "Crypto Scam", "remarks": "Reclassified to Crypto Scam after review."},
        headers=analyst_headers,
    )
    r_no_sup = await client.post(f"/notice/{assess.id}", json={"intermediary": "Test Host"}, headers=sup_headers)
    assert r_no_sup.status_code == 400

    # Analyst cannot call ApproveNotice (403)
    r_an_app = await client.post(
        f"/verify/{assess.id}",
        json={"decision": "ApproveNotice", "remarks": "trying to approve"},
        headers=analyst_headers,
    )
    assert r_an_app.status_code == 403

    # Supervisor approves -> PDF generated with DRAFT mark, verified category, evidence hash, and only confirmed flag
    r_sup_app = await client.post(
        f"/verify/{assess.id}",
        json={"decision": "ApproveNotice", "remarks": "Approved for draft notice."},
        headers=sup_headers,
    )
    assert r_sup_app.status_code == 200
    assert r_sup_app.json()["supervisor_approved"] is True

    r_ok = await client.post(
        f"/notice/{assess.id}",
        json={"intermediary": "Example Registrar", "format": "pdf"},
        headers=sup_headers,
    )
    assert r_ok.status_code == 200
    n_data = r_ok.json()
    assert n_data["verified_category"] == "Crypto Scam"
    assert len(n_data["confirmed_flags_json"]) == 1
    assert n_data["confirmed_flags_json"][0]["id"] == "r_unrealistic"
    assert n_data["file_sha256"]
    assert n_data["evidence_sha256"]

    r_file = await client.get(f"/notices/{n_data['id']}/file", headers=sup_headers)
    assert r_file.status_code == 200
    assert r_file.content.startswith(b"%PDF")


@pytest.mark.asyncio
async def test_evidence_hash_chain_tamper_detection_and_auth(client, db_session, tmp_path):
    _, _, _, ev1, ev2, shot = await _seed_assessment_with_artifacts(db_session, tmp_path)

    # Unauthenticated access to evidence file must fail (401)
    r_unauth = await client.get(f"/evidence/{ev1.id}/file")
    assert r_unauth.status_code == 401

    # Authenticated access succeeds and writes audit_log entry
    r_auth = await client.get(f"/evidence/{ev1.id}/file", headers={"X-Actor-Name": "Inspector B", "X-Actor-Role": "analyst"})
    assert r_auth.status_code == 200
    logs = (
        await db_session.execute(select(AuditLog).where(AuditLog.action == "access_evidence_file"))
    ).scalars().all()
    assert len(logs) == 1

    # Initially valid vault
    ok_res = await verify_vault_chain(db_session)
    assert ok_res["valid"] is True
    assert ok_res["checked_records"] == 2

    # Tamper case 1: modify file on disk -> detected at ev1
    shot.write_bytes(b"TAMPERED-BYTES")
    tamper_file = await verify_vault_chain(db_session)
    assert tamper_file["valid"] is False
    assert tamper_file["first_broken_link"]["evidence_id"] == ev1.id
    assert tamper_file["first_broken_link"]["reason"] == "file_hash_mismatch"

    # Restore file, tamper case 2: edit DB record metadata/source -> detected at ev2
    shot.write_bytes(b"fake-png-bytes-for-test")
    ev2.source_ref = "TAMPERED-SOURCE"
    await db_session.commit()
    tamper_db = await verify_vault_chain(db_session)
    assert tamper_db["valid"] is False
    assert tamper_db["first_broken_link"]["evidence_id"] == ev2.id
    assert tamper_db["first_broken_link"]["reason"] == "record_tampered"


@pytest.mark.asyncio
async def test_exports_csv_xlsx_and_timeline(client, db_session, tmp_path):
    _, scan, assess, _, _, _ = await _seed_assessment_with_artifacts(db_session, tmp_path)

    r_csv = await client.get("/export?format=csv&district=Chennai")
    assert r_csv.status_code == 200
    csv_text = r_csv.content.decode("utf-8")
    assert "Complaint ID" in csv_text
    assert "Verified Classification" in csv_text
    assert "invest-example.test" in csv_text

    r_csv_empty = await client.get("/export?format=csv&district=Madurai")
    assert r_csv_empty.status_code == 200
    assert "invest-example.test" not in r_csv_empty.content.decode("utf-8")

    r_xlsx = await client.get("/export?format=xlsx")
    assert r_xlsx.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
    assert "Consolidated Records" in wb.sheetnames
    assert "Red Flags" in wb.sheetnames

    r_tl = await client.get(f"/timeline/{scan.id}")
    assert r_tl.status_code == 200
    tl = r_tl.json()
    labels = {e["time_label"] for e in tl["events"]}
    assert "Reported Time" in labels
    assert "Captured Time" in labels
