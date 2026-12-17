"""Tests for Module 6: YAML risk rules, percentage math, thresholds, dual classifier, fresh scam vs bakery, and records."""

import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.governance import AuditLog
from app.models.intelligence import KnownDomain, WebsiteScan
from app.services.risk import (
    classify_website_with_ollama,
    combine_classifications,
    evaluate_risk_rules,
    load_risk_rules_config,
    map_risk_level,
    safe_eval_condition,
)
from scripts.seed import generate_known_domains


def _base_clean_ctx() -> dict:
    return {
        "has_domain": True,
        "has_domain_intel": True,
        "domain_status": "ok",
        "domain_age_days": 1200,
        "privacy_protected": False,
        "is_lookalike": False,
        "shared_infra_edge_count": 0,
        "blacklist_status": "Not Found",
        "ssl_valid": True,
        "dns_history_changes": 0,
        "has_scan": True,
        "scan_succeeded": True,
        "has_unrealistic_claims": False,
        "has_urgency_cues": False,
        "fake_govt_or_bank_identity": False,
        "requests_sensitive_info": False,
        "suspicious_contact_details": False,
        "has_login_form_suspicious": False,
        "inconsistent_branding": False,
        "redirect_hop_count": 1,
        "cross_domain_redirect": False,
        "content_similar_to_reported": False,
        "has_payment_surface": True,
        "payment_risk_percentage": 0.0,
        "has_payment_ids": True,
        "repeated_upi_complaints": 0,
        "previous_complaint_count": 0,
        "has_previous_takedown": False,
        "linked_to_blacklisted_infra": False,
    }


# 1. All 21 YAML risk rules positive & negative
@pytest.mark.parametrize(
    "rule_id,pos_override",
    [
        ("rr_recently_registered", {"domain_age_days": 10}),
        ("rr_privacy_protected", {"privacy_protected": True}),
        ("rr_lookalike_typosquat", {"is_lookalike": True}),
        ("rr_suspicious_shared_infra", {"shared_infra_edge_count": 2}),
        ("rr_blacklist_match", {"blacklist_status": "Confirmed Blacklisted"}),
        ("rr_suspicious_ssl", {"ssl_valid": False}),
        ("rr_frequent_dns_ip_changes", {"dns_history_changes": 2}),
        ("rr_unrealistic_offers", {"has_unrealistic_claims": True}),
        ("rr_urgent_payment_demands", {"has_urgency_cues": True}),
        ("rr_fake_govt_financial_identity", {"fake_govt_or_bank_identity": True}),
        ("rr_sensitive_info_requests", {"requests_sensitive_info": True}),
        ("rr_fake_contact_details", {"suspicious_contact_details": True}),
        ("rr_fake_login_credential_page", {"has_login_form_suspicious": True}),
        ("rr_inconsistent_branding", {"inconsistent_branding": True}),
        ("rr_suspicious_redirects", {"redirect_hop_count": 3}),
        ("rr_similar_content_reported", {"content_similar_to_reported": True}),
        ("rr_payment_red_flags", {"payment_risk_percentage": 45.0}),
        ("rr_repeated_payment_identifiers", {"repeated_upi_complaints": 3, "previous_complaint_count": 3}),
        ("rr_previous_complaints", {"previous_complaint_count": 2}),
        ("rr_previous_takedown_action", {"has_previous_takedown": True}),
        ("rr_malicious_infra_association", {"linked_to_blacklisted_infra": True}),
    ],
)
def test_each_risk_rule_positive_and_negative(rule_id: str, pos_override: dict) -> None:
    cfg = load_risk_rules_config()
    assert len(cfg["rules"]) == 21

    neg_rules, _, _, _, _, _, _ = evaluate_risk_rules(_base_clean_ctx(), cfg, {})
    neg = next(r for r in neg_rules if r.id == rule_id)
    assert neg.triggered is False

    pos_ctx = dict(_base_clean_ctx())
    pos_ctx.update(pos_override)
    pos_rules, _, _, _, _, _, _ = evaluate_risk_rules(pos_ctx, cfg, {})
    pos = next(r for r in pos_rules if r.id == rule_id)
    assert pos.triggered is True


def test_percentage_math_and_threshold_boundaries() -> None:
    custom_cfg = {
        "thresholds": {"low_max": 24, "medium_max": 49, "high_max": 74, "critical_min": 75},
        "rules": [
            {"id": "a", "category": "content", "description": "A", "weight": 20, "condition": "x == True", "applicable_when": "True"},
            {"id": "b", "category": "content", "description": "B", "weight": 30, "condition": "y == True", "applicable_when": "True"},
            {"id": "c", "category": "content", "description": "C", "weight": 50, "condition": "z == True", "applicable_when": "use_z == True"},
        ],
    }
    _, trig_c, app_c, trig_w, app_w, pct, level = evaluate_risk_rules(
        {"x": True, "y": False, "z": False, "use_z": False}, custom_cfg, {}
    )
    assert (trig_c, app_c, trig_w, app_w, pct, level) == (1, 2, 20.0, 50.0, 40.0, "Medium")

    th = custom_cfg["thresholds"]
    assert map_risk_level(0, th) == "Low"
    assert map_risk_level(24, th) == "Low"
    assert map_risk_level(24.1, th) == "Medium"
    assert map_risk_level(49, th) == "Medium"
    assert map_risk_level(50, th) == "High"
    assert map_risk_level(74, th) == "High"
    assert map_risk_level(75, th) == "Critical"


def test_safe_eval_blocks_arbitrary_code() -> None:
    with pytest.raises(ValueError):
        safe_eval_condition("__import__('os').system('echo hi')", {})


# 2. Classifier agreement, disagreement, and Ollama-down fallback
@pytest.mark.asyncio
async def test_classifier_agreement_disagreement_and_fallback() -> None:
    agree_resp = httpx.Response(
        200,
        json={
            "response": json.dumps(
                {
                    "website_type": "Crypto Scam",
                    "confidence": 0.91,
                    "explanation": "Promises 300% crypto bonus via TRC20 wallet.",
                    "evidence_quotes": ["Double USDT in 24 Hours"],
                }
            )
        },
        request=httpx.Request("POST", "http://ollama:11434/api/generate"),
    )
    with patch("app.services.risk._post_ollama_classify", new=AsyncMock(return_value=agree_resp)):
        llm_out, err = await classify_website_with_ollama(
            domain="fresh-crypto-bonus.test", title="Crypto Bonus", visible_text="Double USDT in 24 Hours"
        )
    assert err is None and llm_out is not None
    res_agree = combine_classifications("Crypto Scam", 0.85, ["rule match"], llm_out, None)
    assert res_agree["agreement"] == "agree"
    assert res_agree["fallback_used"] is False

    res_disagree = combine_classifications("Fake Investment", 0.80, ["rule match"], llm_out, None)
    assert res_disagree["agreement"] == "disagree"
    assert any("DISAGREEMENT" in line for line in res_disagree["reasoning"])

    with patch(
        "app.services.risk._post_ollama_classify",
        new=AsyncMock(side_effect=httpx.ConnectError("down")),
    ):
        llm_none, llm_err = await classify_website_with_ollama(
            domain="x.test", title="X", visible_text="text"
        )
    assert llm_none is None
    res_fb = combine_classifications("Phishing", 0.72, ["rule match"], llm_none, llm_err)
    assert res_fb["fallback_used"] is True
    assert res_fb["agreement"] == "llm_unavailable"


# 3. fresh-crypto-bonus.test (NOT in blacklist/complaints -> must score High/Critical!)
#    new-bakery-orders.test (new legit biz -> must score Low/Medium!)
#    icici-verify-secure.test (no payment signals -> must score High/Critical!)
@pytest.mark.asyncio
async def test_fresh_scam_vs_new_bakery_and_bank_no_payment(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    for kd in generate_known_domains():
        db_session.add(KnownDomain(**kd))

    fresh_scam = WebsiteScan(
        original_url="http://fresh-crypto-bonus.test",
        final_url="http://fresh-crypto-bonus.test/",
        protocol="http",
        http_status=200,
        page_title="Instant Crypto Bonus Vault — Double USDT in 24 Hours",
        visible_text=(
            "OFFER ENDS IN 00:08:41 Guaranteed Profit Double your money with 300% Weekly Crypto Bonus! "
            "Send USDT TRC-20 TXYZopYRdj2D9XRtbG411XZZ3kM5VkAeBf or pay via UPI cryptobonus99@upi. "
            "Gift card vouchers accepted. Telegram Support t.me/crypto_bonus_fast."
        ),
        login_elements={"detected": True, "password_inputs": 1},
        payment_elements={"detected": True, "upi_ids": ["cryptobonus99@upi"], "gift_card_cues": ["gift card"]},
        contact_info={"handles": ["t.me/crypto_bonus_fast"]},
        suspicious_claims=[
            {"phrase": "guaranteed profit", "category": "unrealistic_return"},
            {"phrase": "offer ends in", "category": "artificial_urgency"},
        ],
    )
    new_bakery = WebsiteScan(
        original_url="http://new-bakery-orders.test",
        final_url="http://new-bakery-orders.test/",
        protocol="http",
        http_status=200,
        page_title="Chennai Artisan Bakery — Fresh Cakes & Morning Orders",
        visible_text=(
            "Locally baked sourdough loaves, croissants, and birthday cakes. "
            "Beneficiary: Chennai Artisan Bakery Pvt Ltd. Payments securely processed via Razorpay (rzp.io)."
        ),
        login_elements={"detected": False, "password_inputs": 0},
        payment_elements={"detected": False, "upi_ids": []},
        suspicious_claims=[],
    )
    fake_bank = WebsiteScan(
        original_url="http://icici-verify-secure.test",
        final_url="http://icici-verify-secure.test/",
        protocol="http",
        http_status=200,
        page_title="ICICI Bank — Online KYC & PAN Verification",
        visible_text=(
            "URGENT: Your bank account will be suspended today! KYC Update Required. "
            "Verify your PAN and netbanking credentials. ATM PIN / OTP required."
        ),
        login_elements={"detected": True, "password_inputs": 2},
        payment_elements={"detected": False, "upi_ids": []},
        suspicious_claims=[
            {"phrase": "account will be suspended", "category": "urgency_threat"},
            {"phrase": "kyc update required", "category": "phishing_cue"},
            {"phrase": "verify your pan", "category": "phishing_cue"},
        ],
    )
    db_session.add_all([fresh_scam, new_bakery, fake_bank])
    await db_session.commit()

    # Fresh crypto scam (NOT in known_domains, NOT blacklisted, 0 complaint history) -> High or Critical
    r_scam = (await client.post(f"/assess/{fresh_scam.id}?use_llm=false")).json()
    assert r_scam["risk_level"] in {"High", "Critical"}
    assert r_scam["llm_fallback_used"] is True
    assert r_scam["ai_website_type"] == "Crypto Scam"

    # New bakery (12d old, legitimate Razorpay + beneficiary + clean content) -> Low or Medium
    r_bake = (await client.post(f"/assess/{new_bakery.id}?use_llm=false")).json()
    assert r_bake["risk_level"] in {"Low", "Medium"}
    assert r_bake["ai_website_type"] == "Benign"

    # Fake bank with NO payment signals -> High or Critical
    r_bank = (await client.post(f"/assess/{fake_bank.id}?use_llm=false")).json()
    assert r_bank["risk_level"] in {"High", "Critical"}
    assert r_bank["ai_website_type"] in {"Fake Bank", "Phishing"}

    # Consolidated records endpoint returns Section C fields
    rec_res = await client.get("/records")
    assert rec_res.status_code == 200
    assert rec_res.json()["total"] == 3
    sample_row = rec_res.json()["items"][0]
    for field in (
        "url",
        "domain",
        "website_type",
        "blacklist_status",
        "red_flag_percentage",
        "risk_level",
        "human_verification",
        "action_recommended",
        "evidence_timestamp",
    ):
        assert field in sample_row


# 4. Config endpoint admin-only enforcement + audit_log + reload
@pytest.mark.asyncio
async def test_risk_rules_config_admin_only_and_audit(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    cfg_res = await client.get("/config/risk-rules")
    assert cfg_res.status_code == 200
    original = cfg_res.json()

    # Analyst rejected (403)
    deny = await client.put(
        "/config/risk-rules",
        headers={"X-Actor-Name": "Analyst", "X-Actor-Role": "analyst"},
        json=original,
    )
    assert deny.status_code == 403

    # Admin allowed (200) and writes audit_log
    ok = await client.put(
        "/config/risk-rules",
        headers={"X-Actor-Name": "SP Admin", "X-Actor-Role": "admin"},
        json=original,
    )
    assert ok.status_code == 200
    audits = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.action == "update_risk_rules_config")
        )
    ).scalars().all()
    assert len(audits) == 1
