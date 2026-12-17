"""Tests for Module 5: Domain intelligence, blacklist statuses, all 16 payment red flags, and infra correlation."""

from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.models.complaint import Complaint
from app.models.intelligence import KnownDomain, WebsiteScan
from app.services.config_loader import load_yaml_config
from app.services.correlation import rebuild_correlations
from app.services.domain_intel import evaluate_blacklist_status
from app.services.extraction import analyze_complaints
from app.services.infra_correlation import build_infrastructure_clusters
from app.services.payments import evaluate_payment_rules_for_signals
from scripts.seed import generate_known_domains, generate_synthetic_complaints_with_truth


# 1. Fixture parsing & simulated label + live-mode disabled guard
@pytest.mark.asyncio
async def test_fixture_intel_has_simulated_label_and_history(client: AsyncClient) -> None:
    res = await client.get("/domains/invest-example.test/intel")
    assert res.status_code == 200
    body = res.json()
    assert body["is_simulated"] is True
    assert body["simulated_label"] == "Simulated fixture data"
    assert body["lookup_mode"] == "fixture"
    assert body["domain_age_days"] == 55
    assert body["is_newly_registered"] is True
    assert len(body["history"]) == 2

    bank = (await client.get("/domains/icici-verify-secure.test/intel")).json()
    assert bank["domain_age_days"] == 6
    assert bank["is_newly_registered"] is True
    assert bank["ssl_serial"] == "0x9F44A1B2C3D4"

    lib = (await client.get("/domains/city-library.test/intel")).json()
    assert lib["domain_age_days"] > 4000
    assert lib["is_newly_registered"] is False
    assert lib["ssl_valid"] is True

    hist = await client.get("/domains/invest-example.test/history")
    assert hist.status_code == 200
    assert hist.json()["simulated_label"] == "Simulated fixture data"
    assert len(hist.json()["history"]) == 2


@pytest.mark.asyncio
async def test_live_mode_disabled_by_default_blocks_refresh(client: AsyncClient) -> None:
    with patch(
        "app.services.domain_intel._load_intel_config",
        return_value={"mode": "live", "allow_live_intel_lookup": False},
    ):
        res = await client.post("/domains/example.com/refresh-intel")
    assert res.status_code == 403
    assert "allow_live_intel_lookup=false" in res.json()["detail"]


# 2. Blacklist status mapping (Confirmed Blacklisted, Reported, Suspected, Not Found, Unknown)
@pytest.mark.asyncio
async def test_blacklist_status_mapping_including_unknown_vs_not_found(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    # Confirmed Blacklisted
    r1 = await client.get("/domains/invest-example.test/blacklist")
    assert r1.status_code == 200
    assert r1.json()["status"] == "Confirmed Blacklisted"

    # Reported
    r2 = await client.get("/domains/apex-invest-tn.test/blacklist")
    assert r2.json()["status"] == "Reported"

    # Suspected
    r3 = await client.get("/domains/invest-examples.test/blacklist")
    assert r3.json()["status"] == "Suspected"

    # Not Found (benign / unseen)
    r4 = await client.get("/domains/city-library.test/blacklist")
    assert r4.json()["status"] == "Not Found"

    # Unknown when an enabled external authorised_feed cannot be checked offline
    with patch(
        "app.services.domain_intel._load_blacklist_config",
        return_value={
            "sources": [
                {
                    "id": "ext_auth",
                    "name": "External Authorised Feed",
                    "type": "authorised_feed",
                    "reliability": "high",
                    "enabled": True,
                }
            ]
        },
    ):
        unknown_res = await evaluate_blacklist_status(db_session, "brand-new-check.test")
    assert unknown_res.status == "Unknown"


# 3. All 16 payment red flags (positive & negative) + weighted math
def _all_rules():
    return load_yaml_config("payment_red_flags.yaml")["rules"]


@pytest.mark.parametrize(
    "rule_id,positive_overrides",
    [
        ("prf_01_repeated_upi_across_complaints", {"max_upi_complaint_count": 3, "repeated_upis": ["sample@upi"]}),
        ("prf_02_upi_inconsistent_with_business", {"upi_ids": ["sample@upi"], "claims_institutional_brand": True}),
        ("prf_03_multiple_unrelated_upis", {"all_cluster_upis": ["a@upi", "b@ybl"]}),
        ("prf_04_payment_link_different_domain", {"external_payment_domains": ["pay-other.test"]}),
        ("prf_05_crypto_only_or_wallet", {"crypto_detected": True}),
        ("prf_06_gift_card_or_voucher", {"gift_card_cues": ["gift card"]}),
        ("prf_07_payment_details_in_image_or_plain_text", {"qr_images": ["QR"], "upi_ids": ["sample@upi"]}),
        ("prf_08_payment_id_changed_between_scans", {"payment_id_changed": True, "previous_scan_upis": ["old@upi"], "upi_ids": ["new@upi"]}),
        ("prf_09_advance_registration_or_processing_fee", {"advance_fee_cues": True}),
        ("prf_10_unauthorised_or_mimicked_gateway", {"unauthorised_gateway_cue": True}),
        ("prf_11_direct_bank_transfer_personal_account", {"bank_transfer_cues": ["bank transfer"]}),
        ("prf_12_anonymous_or_missing_beneficiary", {"beneficiary_visible": False}),
        ("prf_13_high_urgency_payment_pressure", {"urgency_cues": True}),
        ("prf_14_no_cod_or_unrealistic_discount_prepay", {"no_cod_or_extreme_offer": True}),
        ("prf_15_card_or_cvv_pin_harvesting", {"card_fields": ["card_number"]}),
        ("prf_16_international_or_unregulated_channel", {"chat_or_intl_payment": True}),
    ],
)
def test_all_16_payment_red_flags_positive_and_negative(
    rule_id: str, positive_overrides: dict
) -> None:
    rules = _all_rules()
    assert len(rules) == 16

    # Negative baseline (payment surface exists, e.g. Gateway, with beneficiary visible and clean signals)
    clean_signals = {
        "domain": "icicibank.com",
        "payment_modes": ["Gateway"],
        "upi_ids": [],
        "card_fields": [],
        "qr_images": [],
        "bank_transfer_cues": [],
        "gift_card_cues": [],
        "gateway_identified": "Razorpay",
        "external_payment_domains": [],
        "crypto_detected": False,
        "repeated_upis": [],
        "max_upi_complaint_count": 0,
        "all_cluster_upis": [],
        "payment_id_changed": False,
        "previous_scan_upis": [],
        "claims_institutional_brand": False,
        "advance_fee_cues": False,
        "unauthorised_gateway_cue": False,
        "beneficiary_visible": True,
        "urgency_cues": False,
        "no_cod_or_extreme_offer": False,
        "has_credential_pin_form": False,
        "chat_or_intl_payment": False,
    }
    neg_flags, _, _, _, _ = evaluate_payment_rules_for_signals(clean_signals, rules)
    neg_target = next(f for f in neg_flags if f.id == rule_id)
    assert neg_target.triggered is False

    # Positive case
    pos_signals = dict(clean_signals)
    pos_signals.update(positive_overrides)
    pos_flags, _, _, _, _ = evaluate_payment_rules_for_signals(pos_signals, rules)
    pos_target = next(f for f in pos_flags if f.id == rule_id)
    assert pos_target.triggered is True


def test_payment_weighted_percentage_math() -> None:
    custom_rules = [
        {"id": "prf_01_repeated_upi_across_complaints", "name": "R1", "description": "d", "weight": 30, "enabled": True},
        {"id": "prf_05_crypto_only_or_wallet", "name": "R2", "description": "d", "weight": 10, "enabled": True},
        {"id": "prf_06_gift_card_or_voucher", "name": "R3", "description": "d", "weight": 60, "enabled": True},
    ]
    signals = {"payment_modes": ["UPI"], "max_upi_complaint_count": 2, "repeated_upis": ["a@upi"], "crypto_detected": True}
    flags, count, app_w, trig_w, pct = evaluate_payment_rules_for_signals(signals, custom_rules)
    assert count == 2
    assert app_w == 100.0
    assert trig_w == 40.0
    assert pct == 40.0  # Unequal weights: (30 + 10) / 100 * 100 = 40.0%


@pytest.mark.asyncio
async def test_scan_payment_endpoint_for_scam_vs_benign(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    scam_scan = WebsiteScan(
        original_url="https://invest-example.test",
        final_url="http://invest-example.test/",
        protocol="https",
        http_status=200,
        page_title="Apex TN Wealth Multiplier",
        visible_text="LIMITED OFFER ENDS IN 00:14 Guaranteed Profit 300% weekly! Pay via UPI: sample@upi Telegram t.me/tn_wealth_vip",
        login_elements={"detected": True, "password_inputs": 2},
        payment_elements={"detected": True, "upi_ids": ["sample@upi"], "qr_images": ["QR"]},
        contact_info={"handles": ["t.me/tn_wealth_vip"]},
    )
    benign_scan = WebsiteScan(
        original_url="http://city-library.test",
        final_url="http://city-library.test/",
        protocol="http",
        http_status=200,
        page_title="Chennai City Public Library",
        visible_text="Welcome to the municipal reading room. Open Monday to Saturday.",
        login_elements={"detected": False, "password_inputs": 0},
        payment_elements={"detected": False, "upi_ids": []},
    )
    db_session.add_all([scam_scan, benign_scan])
    await db_session.commit()

    r_scam = await client.get(f"/scans/{scam_scan.id}/payment")
    assert r_scam.status_code == 200
    s_json = r_scam.json()
    assert s_json["number_of_red_flags"] >= 5
    assert s_json["payment_risk_percentage"] > 30.0
    assert s_json["verification_status"] == "Pending"
    assert len(s_json["red_flags"]) == 16

    r_ben = await client.get(f"/scans/{benign_scan.id}/payment")
    assert r_ben.status_code == 200
    b_json = r_ben.json()
    assert b_json["number_of_red_flags"] == 0
    assert b_json["payment_risk_percentage"] == 0.0
    assert b_json["illegal_gateway_indicator"] == "No"


# 4. Infrastructure correlation, CDN stoplist, and clustering separation
@pytest.mark.asyncio
async def test_infrastructure_correlation_stoplist_and_clustering(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    records, _ = generate_synthetic_complaints_with_truth()
    for kd in generate_known_domains():
        db_session.add(KnownDomain(**kd))
    for rec in records[:60]:
        db_session.add(
            Complaint(
                complaint_ref=rec["complaint_ref"],
                district=rec["district"],
                category_reported=rec["category_reported"],
                sub_category=rec["sub_category"],
                crime_additional_info=rec["crime_additional_info"],
                complainant_alias=rec["complainant_alias"],
                amount_lost=rec["amount_lost"],
                incident_date=rec["incident_date"],
                status="New",
                raw_row=rec,
            )
        )
    # Add shortlink redirect scan -> invest-example.test
    db_session.add(
        WebsiteScan(
            original_url="http://shortlink.test",
            final_url="http://invest-example.test/",
            protocol="http",
            http_status=200,
        )
    )
    await db_session.commit()

    actor = ActorContext(name="Infra Test", role="analyst")
    await analyze_complaints(db_session, complaint_ids=[], analyze_all=True, use_llm=False, actor=actor)
    await rebuild_correlations(db_session, actor=actor)
    infra = await build_infrastructure_clusters(db_session, actor=actor)

    assert infra.total_clusters >= 4
    assert infra.additional_domains_linked >= 3
    assert any("Cloudflare" in s or "cloudflare" in s for s in infra.stoplisted_cdn_skips)

    # Confirm protected-site.test & cdn-decoy-news.test were NOT merged despite sharing Cloudflare 104.21.10.10
    for cl in infra.clusters:
        assert not ("protected-site.test" in cl.domains and "cdn-decoy-news.test" in cl.domains)

    # Confirm graph exposes infrastructure relation_type filters while keeping complaint campaigns intact
    g_ip = (await client.get("/graph?relation_type=shared_ip")).json()
    assert g_ip["total_edges"] > 0
    assert all(e["relation_type"] == "shared_ip" for e in g_ip["edges"])

    g_ssl = (await client.get("/graph?relation_type=shared_ssl_cert")).json()
    assert g_ssl["total_edges"] > 0

    camps = (await client.get("/campaigns")).json()
    assert all("INFRA-" not in c["name"] for c in camps["items"])
