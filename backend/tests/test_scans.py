"""Tests for Module 4: SSRF protection, redirects, failure classification, DOM detection, and SHA-256 integrity."""

import base64
import importlib.util
from pathlib import Path
import socket
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.integrity import sha256_bytes
from app.models.governance import AuditLog
from app.models.intelligence import WebsiteScan

# Load isolated scanner module cleanly without colliding with backend's `app` package
SCANNER_MAIN_PATH = Path(__file__).resolve().parents[2] / "scanner" / "app" / "main.py"
_spec = importlib.util.spec_from_file_location("scanner_main", SCANNER_MAIN_PATH)
assert _spec and _spec.loader
scanner_main = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scanner_main)

ClaimRule = scanner_main.ClaimRule
DNSResolutionError = scanner_main.DNSResolutionError
SSRFBlockedError = scanner_main.SSRFBlockedError
_classify_failure = scanner_main._classify_failure
_extract_dom_observations = scanner_main._extract_dom_observations
validate_url_for_ssrf = scanner_main.validate_url_for_ssrf

# 1x1 transparent PNG bytes
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


# 1. SSRF Protection tests
@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1:8000/complaints",
        "http://10.0.0.5/admin",
        "http://172.16.0.10/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://localhost/internal",
        "file:///etc/passwd",
        "ftp://invest-example.test/file",
    ],
)
def test_ssrf_blocks_private_loopback_metadata_and_schemes(bad_url: str) -> None:
    with pytest.raises(SSRFBlockedError):
        validate_url_for_ssrf(
            bad_url,
            allowed_hosts={"invest-example.test"},
            allow_external_scan=True,
            resolve_dns=False,
        )


def test_ssrf_blocks_external_host_when_disabled() -> None:
    with pytest.raises(SSRFBlockedError):
        validate_url_for_ssrf(
            "https://example.org/",
            allowed_hosts={"invest-example.test"},
            allow_external_scan=False,
            resolve_dns=False,
        )


def test_ssrf_blocks_domain_resolving_to_private_ip() -> None:
    fake_addrinfo = [(2, 1, 6, "", ("169.254.169.254", 0))]
    with patch.object(scanner_main.socket, "getaddrinfo", return_value=fake_addrinfo):
        with pytest.raises(SSRFBlockedError):
            validate_url_for_ssrf(
                "https://evil-rebind.example/",
                allowed_hosts={"invest-example.test"},
                allow_external_scan=True,
                resolve_dns=True,
            )


def test_ssrf_allows_allowlisted_test_domain_and_raises_dns_on_unresolvable_external() -> None:
    assert (
        validate_url_for_ssrf(
            "https://invest-example.test/login",
            allowed_hosts={"invest-example.test"},
            allow_external_scan=False,
            resolve_dns=True,
        )
        == "invest-example.test"
    )
    with patch.object(scanner_main.socket, "getaddrinfo", side_effect=socket.gaierror("NXDOMAIN")):
        with pytest.raises(DNSResolutionError):
            validate_url_for_ssrf(
                "https://missing-external.example/",
                allowed_hosts=set(),
                allow_external_scan=True,
                resolve_dns=True,
            )


# 2. DOM inspection (scam vs benign) & failure classification tests
def test_dom_inspection_detects_login_registration_payment_and_claims() -> None:
    html = """
    <html><head><title>Apex Trading</title><meta name="description" content="VIP"/></head>
    <body>
      <h1>Register New Investor</h1>
      <form action="/sink" method="post"><input type="password" name="pwd"/></form>
      <p>Guaranteed Profit 300% Weekly Return! Pay via UPI: sample@upi</p>
      <img alt="UPI QR Code" src="data:image/svg+xml;utf8,<svg></svg>" />
      <button>Pay Now</button>
    </body></html>
    """
    vis = "Register New Investor Guaranteed Profit 300% Weekly Return! Pay via UPI: sample@upi Pay Now +919840011001"
    obs = _extract_dom_observations(
        html,
        vis,
        "Apex Trading",
        [ClaimRule(phrase="guaranteed profit", category="unrealistic_return")],
    )
    assert obs["login_elements"]["detected"] is True
    assert obs["login_elements"]["password_inputs"] == 1
    assert obs["registration_elements"]["detected"] is True
    assert obs["payment_elements"]["detected"] is True
    assert "sample@upi" in obs["payment_elements"]["upi_ids"]
    assert len(obs["payment_elements"]["qr_images"]) == 1
    assert "Pay Now" in obs["payment_elements"]["pay_buttons"]
    assert obs["suspicious_claims"][0]["phrase"] == "guaranteed profit"
    assert "+919840011001" in obs["contact_info"]["phones"]


def test_dom_inspection_benign_city_library_zero_false_positives() -> None:
    html = """
    <html><head><title>Chennai City Public Library</title></head>
    <body>
      <h1>Chennai City Public Library</h1>
      <form action="/sink" method="post">
        <input type="text" name="visitor_name" />
        <input type="email" name="visitor_email" />
        <textarea name="message"></textarea>
        <button type="submit">Send Inquiry</button>
      </form>
    </body></html>
    """
    vis = "Chennai City Public Library Open Monday to Saturday. Contact desk@city-library.test"
    obs = _extract_dom_observations(
        html,
        vis,
        "Chennai City Public Library",
        [
            ClaimRule(phrase="guaranteed profit", category="unrealistic_return"),
            ClaimRule(phrase="registration fee", category="advance_fee"),
        ],
    )
    assert obs["login_elements"]["detected"] is False
    assert obs["registration_elements"]["detected"] is False
    assert obs["payment_elements"]["detected"] is False
    assert obs["suspicious_claims"] == []


@pytest.mark.parametrize(
    "status,title,text,expected_reason",
    [
        (403, "Just a moment...", "Verify you are human. Complete the CAPTCHA challenge.", "captcha_bot_protection"),
        (410, "Expired", "This domain registration expired.", "domain_expired"),
        (451, "Blocked", "Not available in your region", "geo_blocked"),
        (401, "Sign In", "Unauthorized", "login_required"),
        (403, "Forbidden", "Access denied by WAF", "access_denied"),
        (404, "Not Found", "Page does not exist", "page_unavailable"),
        (200, "OK", "Normal content", None),
    ],
)
def test_failure_classification_all_types(
    status: int, title: str, text: str, expected_reason: str | None
) -> None:
    reason, _ = _classify_failure(status, title, text)
    assert reason == expected_reason


# 3. End-to-end Backend API tests: /scan, redirect chain, failure recording, screenshot serving, SHA-256 verification
@pytest.mark.asyncio
async def test_scan_api_redirect_tracking_evidence_and_integrity_tamper(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    mock_scanner_reply = {
        "original_url": "http://shortlink.test",
        "final_url": "http://invest-example.test/",
        "protocol": "http",
        "redirect_chain": [
            {"url": "http://shortlink.test/", "status": 302},
            {"url": "http://shortlink.test/hop2", "status": 302},
            {"url": "http://invest-example.test/", "status": 200},
        ],
        "http_status": 200,
        "scanned_at": "2026-12-13T12:00:00+00:00",
        "page_title": "Apex TN Wealth Multiplier",
        "visible_text": "Guaranteed profit sample@upi",
        "meta_tags": {"description": "Apex portal"},
        "screenshot_b64": base64.b64encode(TINY_PNG).decode("ascii"),
        "html_b64": base64.b64encode(b"<html><body>sample@upi</body></html>").decode("ascii"),
        "login_elements": {"detected": True, "password_inputs": 2},
        "registration_elements": {"detected": True},
        "payment_elements": {"detected": True, "upi_ids": ["sample@upi"]},
        "contact_info": {"phones": ["+919840011001"]},
        "suspicious_claims": [{"phrase": "guaranteed profit", "category": "unrealistic_return"}],
        "failure_reason": None,
        "failure_detail": None,
    }

    with patch("app.services.scanner_client._post_scanner", new=AsyncMock(return_value=mock_scanner_reply)):
        res = await client.post("/scan", json={"urls": ["http://shortlink.test"]})
    assert res.status_code == 200
    body = res.json()
    assert body["scanned_count"] == 1
    assert body["succeeded_count"] == 1
    scan = body["scans"][0]
    scan_id = scan["id"]
    assert len(scan["redirect_chain"]) == 3
    assert scan["final_url"] == "http://invest-example.test/"
    assert scan["screenshot_sha256"] == sha256_bytes(TINY_PNG)

    # Read-only screenshot endpoint
    img_res = await client.get(f"/scans/{scan_id}/screenshot")
    assert img_res.status_code == 200
    assert img_res.headers["content-type"] == "image/png"
    assert img_res.headers["x-evidence-sha256"] == scan["screenshot_sha256"]

    # Integrity verification (valid match)
    ver_ok = await client.post(f"/scans/{scan_id}/verify-integrity")
    assert ver_ok.status_code == 200
    assert ver_ok.json()["overall_status"] == "verified"

    # Tamper screenshot on disk -> integrity check must detect mismatch
    stored_scan = (
        await db_session.execute(select(WebsiteScan).where(WebsiteScan.id == scan_id))
    ).scalar_one()
    Path(stored_scan.screenshot_path).write_bytes(TINY_PNG + b"tampered")

    ver_bad = await client.post(f"/scans/{scan_id}/verify-integrity")
    assert ver_bad.status_code == 200
    assert ver_bad.json()["overall_status"] == "mismatch"
    ss_check = next(a for a in ver_bad.json()["artifacts"] if a["artifact_type"] == "screenshot")
    assert ss_check["status"] == "mismatch"

    # Audit log must contain scan + integrity checks
    audits = (await db_session.execute(select(AuditLog))).scalars().all()
    actions = {a.action for a in audits}
    assert "scan_website" in actions
    assert "verify_scan_integrity" in actions


@pytest.mark.asyncio
async def test_scan_records_failures_and_never_drops_them(client: AsyncClient) -> None:
    with patch(
        "app.services.scanner_client._post_scanner",
        new=AsyncMock(side_effect=httpx.ConnectError("Scanner offline")),
    ):
        res = await client.post("/scan", json={"urls": ["http://slow-site.test"]})
    assert res.status_code == 200
    data = res.json()
    assert data["failed_count"] == 1
    assert data["scans"][0]["failure_reason"] == "page_unavailable"

    listed = await client.get("/scans?outcome=failed")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1


def test_ssrf_blocks_redirect_into_private_or_metadata_ip() -> None:
    """Verify every hop in a redirect chain is validated for SSRF."""
    redirect_hops = [
        "http://shortlink.test/",
        "http://127.0.0.1:8000/complaints",
    ]
    # First hop allowed (allowlisted)
    assert (
        validate_url_for_ssrf(
            redirect_hops[0],
            allowed_hosts={"shortlink.test"},
            allow_external_scan=False,
            resolve_dns=False,
        )
        == "shortlink.test"
    )
    # Second hop into loopback/private IP must be blocked
    with pytest.raises(SSRFBlockedError):
        validate_url_for_ssrf(
            redirect_hops[1],
            allowed_hosts={"shortlink.test"},
            allow_external_scan=False,
            resolve_dns=False,
        )
