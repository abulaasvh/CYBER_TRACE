"""Tests for Module 2: 3-layer extraction, normalisation, false positives, LLM retry/fallback, and API."""

import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.governance import AuditLog
from app.services.extraction import (
    deobfuscate,
    extract_for_complaint,
    extract_regex_and_spacy,
    normalize_indicator,
)


def _find(items: list[dict], itype: str) -> list[dict]:
    return [i for i in items if i["indicator_type"] == itype]


# 1-14: Individual indicator types & obfuscation
def test_extract_url_with_scheme_and_domain() -> None:
    res = extract_regex_and_spacy("Visit https://invest-example.test/register?ref=1.")
    assert any(i["normalized_value"] == "https://invest-example.test/register?ref=1" for i in _find(res, "url"))
    assert any(i["normalized_value"] == "invest-example.test" for i in _find(res, "domain"))


def test_extract_schemeless_url() -> None:
    res = extract_regex_and_spacy("Open invest-example.test/login immediately")
    assert any(i["normalized_value"] == "https://invest-example.test/login" for i in _find(res, "url"))
    assert any(i["normalized_value"] == "invest-example.test" for i in _find(res, "domain"))


def test_extract_obfuscated_hxxp_and_dot_url() -> None:
    res = extract_regex_and_spacy("Blocked link hxxps://Invest-Example[.]test/pay(dot)php?id=9")
    urls = _find(res, "url")
    assert len(urls) == 1
    assert urls[0]["normalized_value"] == "https://invest-example.test/pay.php?id=9"
    assert any(i["normalized_value"] == "invest-example.test" for i in _find(res, "domain"))


def test_extract_obfuscated_standalone_domain() -> None:
    assert deobfuscate("tn-govt-jobs-portal(dot)test,") == "tn-govt-jobs-portal.test"
    res = extract_regex_and_spacy("Portal is TN-Govt-Jobs-Portal[.]test.")
    domains = _find(res, "domain")
    assert len(domains) == 1
    assert domains[0]["normalized_value"] == "tn-govt-jobs-portal.test"


def test_extract_email_without_leaking_email_domain_or_upi() -> None:
    res = extract_regex_and_spacy("Write to Claim100@Mail-Sim.test or user@gmail.com")
    emails = [i["normalized_value"] for i in _find(res, "email")]
    assert "claim100@mail-sim.test" in emails
    assert "user@gmail.com" in emails
    assert _find(res, "upi") == []
    assert _find(res, "domain") == []


def test_exclude_well_known_benign_domains() -> None:
    res = extract_regex_and_spacy("Searched on https://google.com and https://gmail.com")
    assert _find(res, "domain") == []


def test_watchlisted_domain_kept_even_if_standalone() -> None:
    res = extract_regex_and_spacy("Reported domain invest-example.test today")
    assert any(i["normalized_value"] == "invest-example.test" for i in _find(res, "domain"))


@pytest.mark.parametrize(
    "raw_phone,expected",
    [
        ("+919840011001", "+919840011001"),
        ("+91 98400 11001", "+919840011001"),
        ("98400-11001", "+919840011001"),
        ("9840011001", "+919840011001"),
    ],
)
def test_extract_indian_phone_formats(raw_phone: str, expected: str) -> None:
    res = extract_regex_and_spacy(f"Caller contacted victim via {raw_phone} yesterday.")
    phones = _find(res, "phone")
    assert len(phones) == 1
    assert phones[0]["normalized_value"] == expected


def test_reject_false_positive_numbers_as_phones() -> None:
    text = (
        "Lost Rs. 45000 and Rs. 9840011001 total; UTR 984001100123; "
        "date 20261118; order ID 776655443322; starting with 1234567890."
    )
    res = extract_regex_and_spacy(text)
    assert _find(res, "phone") == []


def test_extract_upi_ids_with_punctuation() -> None:
    res = extract_regex_and_spacy("Paid to sample@upi. Also tried tnjobs.hr@okaxis, megadeals.pay@ybl!")
    upis = {i["normalized_value"] for i in _find(res, "upi")}
    assert upis == {"sample@upi", "tnjobs.hr@okaxis", "megadeals.pay@ybl"}


def test_extract_telegram_link_and_handle() -> None:
    res = extract_regex_and_spacy("Joined t.me/TN_Wealth_VIP and Telegram handle @tn_alerts")
    tgs = {i["normalized_value"] for i in _find(res, "telegram")}
    assert tgs == {"t.me/tn_wealth_vip", "@tn_alerts"}


def test_extract_whatsapp_link_and_context_number() -> None:
    res = extract_regex_and_spacy("Messaged wa.me/919840011223 and WhatsApp no: 98400 22002")
    was = {i["normalized_value"] for i in _find(res, "whatsapp")}
    assert was == {"wa.me/919840011223", "wa.me/919840022002"}


def test_extract_instagram_and_facebook() -> None:
    res = extract_regex_and_spacy(
        "Saw instagram.com/fake_shop_tn, IG @chennai_megadeals_official, and https://fb.com/fastloan.tn"
    )
    igs = {i["normalized_value"] for i in _find(res, "instagram")}
    fbs = {i["normalized_value"] for i in _find(res, "facebook")}
    assert igs == {"instagram.com/fake_shop_tn", "@chennai_megadeals_official"}
    assert fbs == {"facebook.com/fastloan.tn"}


def test_extract_payment_links_crypto_and_qr() -> None:
    text = (
        "Clicked https://rzp.io/l/fake123 and upi://pay?pa=fraud@upi&pn=Apex, "
        "sent USDT to TRC20 wallet TXYZopYRdj2D9XRtbG411XZZ3kM5VkAeBf, "
        "also ETH 0x71C7656EC7ab88b098defB751B7401B5f6d8976F and BTC bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4 "
        "after Scan QR code."
    )
    res = extract_regex_and_spacy(text)
    assert len(_find(res, "payment_link")) == 2
    wallets = {i["normalized_value"] for i in _find(res, "crypto_wallet")}
    assert len(wallets) == 3
    assert len(_find(res, "qr_mention")) == 1


def test_mixed_tamil_english_narrative_tn_2026_001() -> None:
    text = (
        "Saw Telegram channel t.me/tn_wealth_vip promising 3x weekly stock profit on "
        "https://invest-example.test. Transferred Rs. 45000 to UPI sample@upi after speaking "
        "with +919840011001. லாபம் கிடைக்கும் என்று நம்பி பணம் அனுப்பினேன்; now account blocked."
    )
    res = extract_regex_and_spacy(text)
    assert any(i["normalized_value"] == "t.me/tn_wealth_vip" for i in _find(res, "telegram"))
    assert any(i["normalized_value"] == "invest-example.test" for i in _find(res, "domain"))
    assert any(i["normalized_value"] == "sample@upi" for i in _find(res, "upi"))
    assert any(i["normalized_value"] == "+919840011001" for i in _find(res, "phone"))
    # Offsets must match exact substring in original text
    upi_item = _find(res, "upi")[0]
    span = upi_item["offsets"][0]
    assert text[span["start"] : span["end"]] == "sample@upi"


def test_deduplication_keeps_all_offsets() -> None:
    text = "Visit https://invest-example.test today. Again https://invest-example.test!"
    res = extract_regex_and_spacy(text)
    urls = _find(res, "url")
    assert len(urls) == 1
    assert len(urls[0]["offsets"]) == 2


def test_normalize_indicator_strips_trailing_punctuation() -> None:
    assert normalize_indicator("domain", "Invest-Example[.]test),;") == "invest-example.test"


# 18-22: Ollama LLM mocking (valid JSON, invalid JSON retry, double invalid -> fallback, unreachable -> fallback)
@pytest.mark.asyncio
async def test_llm_merge_keeps_highest_confidence_and_all_sources() -> None:
    mock_resp = httpx.Response(
        200,
        json={
            "response": json.dumps(
                {
                    "indicators": [
                        {
                            "indicator_type": "upi",
                            "raw_value": "sample@upi",
                            "confidence": 0.99,
                            "context_note": "Primary collection handle",
                        },
                        {
                            "indicator_type": "telegram",
                            "raw_value": "@hidden_tn_admin",
                            "confidence": 0.82,
                            "context_note": "Mentioned in Tanglish context",
                        },
                    ],
                    "language_notes": "Tamil+English",
                }
            )
        },
        request=httpx.Request("POST", "http://ollama:11434/api/generate"),
    )
    with patch("app.services.extraction._post_ollama_generate", new=AsyncMock(return_value=mock_resp)):
        items, fallback_used, _ = await extract_for_complaint(
            "Paid to sample@upi via hidden admin", use_llm=True
        )
    assert fallback_used is False
    upi = next(i for i in items if i["indicator_type"] == "upi")
    assert upi["confidence"] == 0.99
    assert set(upi["sources"]) == {"regex", "llm"}
    assert any(i["normalized_value"] == "@hidden_tn_admin" for i in items)


@pytest.mark.asyncio
async def test_llm_invalid_json_retries_once_and_succeeds() -> None:
    bad_resp = httpx.Response(
        200,
        json={"response": "not valid json {"},
        request=httpx.Request("POST", "http://ollama:11434/api/generate"),
    )
    good_resp = httpx.Response(
        200,
        json={"response": json.dumps({"indicators": [{"indicator_type": "upi", "raw_value": "sample@upi", "confidence": 0.9}]})},
        request=httpx.Request("POST", "http://ollama:11434/api/generate"),
    )
    mock_post = AsyncMock(side_effect=[bad_resp, good_resp])
    with patch("app.services.extraction._post_ollama_generate", new=mock_post):
        items, fallback_used, _ = await extract_for_complaint("Paid sample@upi", use_llm=True)
    assert mock_post.await_count == 2
    assert fallback_used is False
    assert any(i["normalized_value"] == "sample@upi" for i in items)


@pytest.mark.asyncio
async def test_llm_invalid_json_twice_triggers_fallback() -> None:
    bad_resp = httpx.Response(
        200,
        json={"response": "{broken"},
        request=httpx.Request("POST", "http://ollama:11434/api/generate"),
    )
    mock_post = AsyncMock(side_effect=[bad_resp, bad_resp])
    with patch("app.services.extraction._post_ollama_generate", new=mock_post):
        items, fallback_used, reason = await extract_for_complaint("Paid sample@upi", use_llm=True)
    assert mock_post.await_count == 2
    assert fallback_used is True
    assert reason and "invalid JSON" in reason
    assert any(i["normalized_value"] == "sample@upi" for i in items)


@pytest.mark.asyncio
async def test_ollama_down_fallback_and_audit_log(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    csv_data = (
        "Complaint ID,District,Category,Crime Additional Information\n"
        "TN-2026-001,Chennai,Financial Fraud,Saw t.me/tn_wealth_vip and https://invest-example.test paid sample@upi from +919840011001\n"
    ).encode("utf-8")
    up_res = await client.post(
        "/complaints/upload",
        files={"file": ("demo.csv", csv_data, "text/csv")},
    )
    assert up_res.status_code == 200

    list_res = await client.get("/complaints")
    comp_id = list_res.json()["items"][0]["id"]

    with patch(
        "app.services.extraction._post_ollama_generate",
        new=AsyncMock(side_effect=httpx.ConnectError("Connection refused")),
    ):
        an_res = await client.post("/analyze", json={"complaint_ids": [comp_id], "use_llm": True})
    assert an_res.status_code == 200
    body = an_res.json()
    assert body["status"] == "completed_with_fallback"
    assert body["fallback_used"] is True
    assert "ConnectError" in (body["fallback_reason"] or "")
    assert body["analyzed_count"] == 1

    # Verify audit log recorded fallback
    audits = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.action == "analyze_complaints")
        )
    ).scalars().all()
    assert len(audits) == 1
    assert audits[0].details["fallback_used"] is True

    # Verify /complaints/{id}/indicators & /indicators filters
    comp_inds = await client.get(f"/complaints/{comp_id}/indicators")
    assert comp_inds.status_code == 200
    ci_json = comp_inds.json()
    assert ci_json["fallback_used"] is True
    norms = {i["normalized_value"] for i in ci_json["indicators"]}
    assert "invest-example.test" in norms
    assert "sample@upi" in norms

    filtered = await client.get("/indicators?indicator_type=upi&search=sample")
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1

    missing = await client.get("/complaints/99999/indicators")
    assert missing.status_code == 404


def test_spacy_org_hint_adds_nlp_source() -> None:
    res = extract_regex_and_spacy(
        "ICICI Bank customer support warned about https://icici-verify-secure.test immediately."
    )
    urls = _find(res, "url")
    assert len(urls) == 1
    assert "regex" in urls[0]["sources"]
    assert "nlp" in urls[0]["sources"]


def test_spacy_money_or_date_false_positive_guard() -> None:
    res = extract_regex_and_spacy(
        "On 2026-11-18 victim lost INR 7500000000? No, actually lost Rs 65000 and reference 887766554433."
    )
    assert _find(res, "phone") == []


@pytest.mark.asyncio
async def test_analyze_no_matching_ids_returns_zero(client: AsyncClient) -> None:
    res = await client.post("/analyze", json={"complaint_ids": [999999], "use_llm": False})
    assert res.status_code == 200
    assert res.json()["analyzed_count"] == 0
    assert res.json()["total_indicators"] == 0


@pytest.mark.asyncio
async def test_indicators_source_filter_and_reanalyze_idempotent(client: AsyncClient) -> None:
    csv_data = (
        "Complaint ID,District,Category,Crime Additional Information\n"
        "TN-IDEMP-1,Salem,Job Fraud,Apply at https://tn-govt-jobs-portal.test pay tnjobs.hr@okaxis\n"
    ).encode("utf-8")
    await client.post("/complaints/upload", files={"file": ("idemp.csv", csv_data, "text/csv")})
    comp_id = (await client.get("/complaints")).json()["items"][0]["id"]

    await client.post("/analyze", json={"complaint_ids": [comp_id], "use_llm": False})
    await client.post("/analyze", json={"complaint_ids": [comp_id], "use_llm": False})

    res = await client.get("/indicators?source=regex")
    assert res.status_code == 200
    assert res.json()["total"] == 3  # url, domain, upi (no duplicates after re-analyze)


def test_upi_email_hyphenated_domain_boundary_cases() -> None:
    text = (
        "Contact alerts@icici-verify-secure.test or support@sbi-kyc-update.test "
        "or info@paytm-help-desk.local; never pay sample@upi or tnjobs.hr@okaxis."
    )
    res = extract_regex_and_spacy(text)
    emails = {i["normalized_value"] for i in _find(res, "email")}
    upis = {i["normalized_value"] for i in _find(res, "upi")}
    assert "alerts@icici-verify-secure.test" in emails
    assert "support@sbi-kyc-update.test" in emails
    assert "info@paytm-help-desk.local" in emails
    # Must NOT leak alerts@icici, support@sbi, or info@paytm as UPI IDs
    assert upis == {"sample@upi", "tnjobs.hr@okaxis"}
