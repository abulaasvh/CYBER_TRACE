"""Passive payment intelligence & 16 configurable weighted payment red flags."""

import re
from typing import Any, Optional
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.models.complaint import Indicator
from app.models.intelligence import PaymentIntel, WebsiteScan
from app.schemas.intelligence import PaymentIntelResponse, PaymentRedFlagResult
from app.services.audit import record_audit
from app.services.config_loader import load_yaml_config
from app.services.correlation import normalize_domain_name

OFFICIAL_BANK_DOMAINS: set[str] = {
    "icicibank.com",
    "onlinesbi.sbi",
    "sbi.co.in",
    "hdfcbank.com",
    "axisbank.com",
    "indianbank.in",
    "npci.org.in",
    "paytm.com",
    "phonepe.com",
}

GATEWAY_PATTERNS: list[tuple[str, str, str]] = [
    ("razorpay", "Razorpay", "rzp.io"),
    ("rzp.io", "Razorpay", "rzp.io"),
    ("paytm", "Paytm", "paytm.me"),
    ("phonepe", "PhonePe", "phon.pe"),
    ("cashfree", "Cashfree", "cashfree.com"),
    ("stripe", "Stripe", "stripe.com"),
    ("upi://pay", "Direct UPI Intent", "npci.org.in"),
]


def _load_payment_red_flags() -> list[dict[str, Any]]:
    try:
        cfg = load_yaml_config("payment_red_flags.yaml")
        return list(cfg.get("rules", []) or [])
    except FileNotFoundError:
        return []


def evaluate_payment_rules_for_signals(signals: dict[str, Any], rules: list[dict[str, Any]]) -> tuple[
    list[PaymentRedFlagResult], int, float, float, float
]:
    """Evaluate all 16 configurable payment red flags with weighted scoring.

    Percentage = (triggered_weight / applicable_weight) * 100.
    Never treats all flags equally; uses exact YAML weights.
    """
    has_any_payment_surface = bool(
        signals.get("payment_modes")
        or signals.get("upi_ids")
        or signals.get("card_fields")
        or signals.get("has_credential_pin_form")
    )

    triggered_checks: dict[str, tuple[bool, str]] = {
        "prf_01_repeated_upi_across_complaints": (
            signals.get("max_upi_complaint_count", 0) >= 2,
            (
                f"UPI handle(s) {', '.join(signals.get('repeated_upis', []))} appear across "
                f"{signals.get('max_upi_complaint_count', 0)} distinct complaints."
                if signals.get("max_upi_complaint_count", 0) >= 2
                else "No UPI ID repeated across multiple complaints."
            ),
        ),
        "prf_02_upi_inconsistent_with_business": (
            bool(signals.get("upi_ids")) and bool(signals.get("claims_institutional_brand")),
            (
                f"Site claims institutional/corporate identity while collecting via personal UPI ({', '.join(signals.get('upi_ids', []))})."
                if signals.get("upi_ids") and signals.get("claims_institutional_brand")
                else "No mismatch between institutional claim and personal UPI observed."
            ),
        ),
        "prf_03_multiple_unrelated_upis": (
            len(signals.get("all_cluster_upis", [])) >= 2,
            (
                f"Multiple distinct UPI handles linked ({', '.join(signals.get('all_cluster_upis', []))})."
                if len(signals.get("all_cluster_upis", [])) >= 2
                else "Fewer than 2 distinct UPI handles associated."
            ),
        ),
        "prf_04_payment_link_different_domain": (
            bool(signals.get("external_payment_domains")),
            (
                f"Payment link redirects or points to external domain(s): {', '.join(signals.get('external_payment_domains', []))}."
                if signals.get("external_payment_domains")
                else "No cross-domain payment link redirection detected."
            ),
        ),
        "prf_05_crypto_only_or_wallet": (
            bool(signals.get("crypto_detected")),
            (
                "Cryptocurrency wallet / crypto-only transfer requested."
                if signals.get("crypto_detected")
                else "No cryptocurrency payment request observed."
            ),
        ),
        "prf_06_gift_card_or_voucher": (
            bool(signals.get("gift_card_cues")),
            (
                f"Requests untraceable gift cards/vouchers ({', '.join(signals.get('gift_card_cues', []))})."
                if signals.get("gift_card_cues")
                else "No gift-card or voucher payment demand detected."
            ),
        ),
        "prf_07_payment_details_in_image_or_plain_text": (
            bool(signals.get("qr_images")) or (bool(signals.get("upi_ids")) and not signals.get("gateway_identified")),
            (
                "Payment credentials/QR rendered as raw image or plain text without regulated merchant checkout."
                if (signals.get("qr_images") or (signals.get("upi_ids") and not signals.get("gateway_identified")))
                else "No raw plain-text/image payment bypass detected."
            ),
        ),
        "prf_08_payment_id_changed_between_scans": (
            bool(signals.get("payment_id_changed")),
            (
                f"Payment UPI rotated between scans of {signals.get('domain')} (previous: {signals.get('previous_scan_upis')}, current: {signals.get('upi_ids')})."
                if signals.get("payment_id_changed")
                else "No payment ID rotation detected across scans."
            ),
        ),
        "prf_09_advance_registration_or_processing_fee": (
            bool(signals.get("advance_fee_cues")),
            (
                "Demands upfront registration or processing fee prior to promised benefit/payout."
                if signals.get("advance_fee_cues")
                else "No advance-fee demand detected."
            ),
        ),
        "prf_10_unauthorised_or_mimicked_gateway": (
            bool(signals.get("unauthorised_gateway_cue")),
            (
                "Payment prompt or credential collection operates outside an authorised merchant/bank domain."
                if signals.get("unauthorised_gateway_cue")
                else "No unauthorised/mimicked gateway cue detected."
            ),
        ),
        "prf_11_direct_bank_transfer_personal_account": (
            bool(signals.get("bank_transfer_cues")),
            (
                f"Direct bank transfer / IMPS / NEFT requested ({', '.join(signals.get('bank_transfer_cues', []))})."
                if signals.get("bank_transfer_cues")
                else "No direct bank transfer prompt observed."
            ),
        ),
        "prf_12_anonymous_or_missing_beneficiary": (
            has_any_payment_surface and not signals.get("beneficiary_visible"),
            (
                "Payment method offers no verified legal beneficiary or registered merchant name."
                if (has_any_payment_surface and not signals.get("beneficiary_visible"))
                else "Beneficiary identity status not anomalous."
            ),
        ),
        "prf_13_high_urgency_payment_pressure": (
            bool(signals.get("urgency_cues")) and has_any_payment_surface,
            (
                "Countdown timer, flash sale urgency, or suspension threat paired with payment/credential prompt."
                if (signals.get("urgency_cues") and has_any_payment_surface)
                else "No high-urgency payment pressure detected."
            ),
        ),
        "prf_14_no_cod_or_unrealistic_discount_prepay": (
            bool(signals.get("no_cod_or_extreme_offer")),
            (
                "Prepaid-only requirement combined with extreme 80-90% discount or guaranteed return claims."
                if signals.get("no_cod_or_extreme_offer")
                else "No prepaid extreme-offer pattern detected."
            ),
        ),
        "prf_15_card_or_cvv_pin_harvesting": (
            bool(signals.get("card_fields")) or bool(signals.get("has_credential_pin_form")),
            (
                "Raw card/CVV inputs or ATM PIN/OTP fields collected directly on unverified domain."
                if (signals.get("card_fields") or signals.get("has_credential_pin_form"))
                else "No raw card/CVV/PIN harvesting inputs detected."
            ),
        ),
        "prf_16_international_or_unregulated_channel": (
            bool(signals.get("chat_or_intl_payment")),
            (
                "Payment coordination relies on unregulated chat channels (Telegram/WhatsApp) or offshore wire."
                if signals.get("chat_or_intl_payment")
                else "No chat-only or international wire coordination observed."
            ),
        ),
    }

    results: list[PaymentRedFlagResult] = []
    applicable_weight = 0.0
    triggered_weight = 0.0
    triggered_count = 0

    for rule in rules:
        if not rule.get("enabled", True):
            continue
        rid = str(rule["id"])
        weight = float(rule.get("weight", 10))
        is_applicable = has_any_payment_surface
        is_trig, reason = triggered_checks.get(rid, (False, "Rule not applicable."))
        if not is_applicable:
            is_trig = False
            reason = "Not applicable: no payment collection elements observed on site."

        if is_applicable:
            applicable_weight += weight
            if is_trig:
                triggered_weight += weight
                triggered_count += 1

        results.append(
            PaymentRedFlagResult(
                id=rid,
                name=str(rule.get("name", rid)),
                description=str(rule.get("description", "")),
                weight=weight,
                applicable=is_applicable,
                triggered=is_trig,
                reason=reason,
            )
        )

    pct = round((triggered_weight / applicable_weight) * 100.0, 1) if applicable_weight > 0 else 0.0
    return results, triggered_count, applicable_weight, triggered_weight, pct


async def analyze_scan_payment(
    db: AsyncSession,
    *,
    scan: WebsiteScan,
    actor: Optional[ActorContext] = None,
) -> PaymentIntelResponse:
    """Extract passive payment modes, gateway cues, and evaluate all 16 payment red flags."""
    parsed = urlparse(scan.final_url or scan.original_url)
    domain = normalize_domain_name(parsed.hostname or "")
    vis_text = scan.visible_text or ""
    lower_text = f"{scan.page_title or ''} {vis_text}".lower()

    pe = dict(scan.payment_elements or {})
    le = dict(scan.login_elements or {})
    ci = dict(scan.contact_info or {})
    claims = list(scan.suspicious_claims or [])

    upi_ids = list(pe.get("upi_ids") or [])
    qr_images = list(pe.get("qr_images") or [])
    pay_buttons = list(pe.get("pay_buttons") or [])
    card_fields = list(pe.get("card_fields") or [])
    bank_transfer_cues = list(pe.get("bank_transfer_cues") or [])
    gift_card_cues = list(pe.get("gift_card_cues") or [])

    # Payment modes detection (all standard categories)
    modes: list[str] = []
    if upi_ids or "pay via upi" in lower_text or "upi" in lower_text:
        modes.append("UPI")
    if qr_images or "qr code" in lower_text or "scan qr" in lower_text:
        modes.append("UPI QR" if upi_ids or "upi" in lower_text else "QR Payment")
    if bank_transfer_cues or "bank transfer" in lower_text:
        modes.append("Bank Account Transfer")
    if any(k in lower_text for k in ("imps", "neft", "rtgs")):
        modes.append("IMPS/NEFT/RTGS")
    if card_fields:
        modes.append("Card")
    if "netbanking" in lower_text or "net banking" in lower_text:
        modes.append("Net Banking")
    if any(k in lower_text for k in ("usdt", "bitcoin", "btc", "crypto wallet", "trc20")):
        modes.append("Crypto")
    if gift_card_cues or "gift card" in lower_text or "voucher" in lower_text:
        modes.append("Gift Card / Voucher")
    if any(k in lower_text for k in ("wallet", "paytm wallet", "phonepe wallet")):
        modes.append("Wallet")
    if any(k in lower_text for k in ("wire transfer", "swift", "western union", "international")):
        modes.append("International Method")

    gateway_identified: Optional[str] = None
    gateway_domain: Optional[str] = None
    for pat, g_name, g_dom in GATEWAY_PATTERNS:
        if pat in lower_text:
            gateway_identified = g_name
            gateway_domain = g_dom
            if "Gateway" not in modes:
                modes.append("Gateway")
            break

    # Cross-check payment links / external domains in visible text
    external_payment_domains: list[str] = []
    for url_m in re.findall(r"https?://([a-z0-9.-]+)/[^\s]*", lower_text):
        h = normalize_domain_name(url_m)
        if h and h != domain and any(k in h for k in ("pay", "rzp", "cashfree", "checkout")):
            external_payment_domains.append(h)
    if external_payment_domains and "Payment Link" not in modes:
        modes.append("Payment Link")

    # Repeated UPI across complaints + multiple unrelated UPIs across earlier scans/complaints
    repeated_upis: list[str] = []
    max_upi_cnt = 0
    if upi_ids:
        for u in upi_ids:
            cnt = (
                await db.execute(
                    select(func.count(func.distinct(Indicator.complaint_id))).where(
                        Indicator.indicator_type == "upi",
                        Indicator.normalized_value == u.lower(),
                    )
                )
            ).scalar_one()
            max_upi_cnt = max(max_upi_cnt, cnt)
            if cnt >= 2:
                repeated_upis.append(u)

    # Check earlier scans for same domain (to detect rotating payment IDs prf_08)
    prev_scans = (
        await db.execute(
            select(WebsiteScan).where(
                WebsiteScan.id != scan.id,
                WebsiteScan.original_url.ilike(f"%{domain}%"),
            )
        )
    ).scalars().all()
    prev_upis: set[str] = set()
    for ps in prev_scans:
        for u in (ps.payment_elements or {}).get("upi_ids", []) or []:
            prev_upis.add(str(u).lower())
    curr_upis_low = {u.lower() for u in upi_ids}
    payment_id_changed = bool(prev_upis and curr_upis_low and prev_upis != curr_upis_low)

    # Look-alike/companion UPIs across same-host scans/complaints
    all_upis = sorted({u.lower() for u in upi_ids} | prev_upis)

    # Beneficiary visibility (only true if formal registered entity / merchant badge explicitly shown)
    beneficiary_match = re.search(r"(?:beneficiary|merchant\s*name|pay\s*to)\s*:\s*([A-Za-z0-9 &.,-]{3,60})", vis_text, re.I)
    beneficiaries = [beneficiary_match.group(1).strip()] if beneficiary_match else []
    beneficiary_visible = bool(beneficiaries)
    qr_beneficiary_visible = False  # Passive DOM never assumes hidden QR beneficiary text

    has_cred_pin = bool(le.get("detected")) and any(k in lower_text for k in ("atm pin", "otp", "cvv", "netbanking"))
    claims_institutional = any(
        k in lower_text
        for k in ("wealth", "trading", "govt", "government", "bank", "portal", "skill mission", "recruitment")
    )
    advance_fee = any(k in lower_text for k in ("registration fee", "processing fee", "refundable"))
    urgency = any(k in lower_text for k in ("ends in", "limited offer", "will be suspended", "flash sale", "urgent"))
    no_cod_extreme = ("no cod" in lower_text or "300% weekly" in lower_text or "guaranteed profit" in lower_text) and any(
        k in lower_text for k in ("90% off", "300%", "3x weekly", "double")
    )
    chat_intl = any(k in lower_text for k in ("telegram", "t.me/", "whatsapp", "wa.me/", "wire transfer"))

    signals = {
        "domain": domain,
        "payment_modes": modes,
        "upi_ids": upi_ids,
        "card_fields": card_fields,
        "qr_images": qr_images,
        "bank_transfer_cues": bank_transfer_cues,
        "gift_card_cues": gift_card_cues,
        "gateway_identified": gateway_identified,
        "external_payment_domains": sorted(set(external_payment_domains)),
        "crypto_detected": "Crypto" in modes,
        "repeated_upis": repeated_upis,
        "max_upi_complaint_count": max_upi_cnt,
        "all_cluster_upis": all_upis,
        "payment_id_changed": payment_id_changed,
        "previous_scan_upis": sorted(prev_upis),
        "claims_institutional_brand": claims_institutional,
        "advance_fee_cues": advance_fee,
        "unauthorised_gateway_cue": (
            (bool(modes) or has_cred_pin) and domain not in OFFICIAL_BANK_DOMAINS and not gateway_identified
        ),
        "beneficiary_visible": beneficiary_visible,
        "urgency_cues": urgency,
        "no_cod_or_extreme_offer": no_cod_extreme,
        "has_credential_pin_form": has_cred_pin,
        "chat_or_intl_payment": chat_intl and (bool(modes) or bool(ci.get("handles"))),
    }

    rules = _load_payment_red_flags()
    flag_results, flag_count, app_w, trig_w, pct = evaluate_payment_rules_for_signals(signals, rules)

    anon_ind = bool(modes) and not beneficiary_visible
    susp_ind = flag_count > 0 or pct >= 25.0
    if not modes and not has_cred_pin:
        illegal_gw = "No"
    elif signals["unauthorised_gateway_cue"] and flag_count >= 2:
        illegal_gw = "Requires Verification"
    else:
        illegal_gw = "Requires Verification" if susp_ind else "No"

    triggered_names = [f.name for f in flag_results if f.triggered]
    explanation = (
        f"AI-assisted payment assessment flagged {flag_count} red flag(s) "
        f"(weighted score {pct}%: {trig_w}/{app_w}). "
        + (f"Primary drivers: {'; '.join(triggered_names[:4])}." if triggered_names else "No payment red flags triggered.")
    )

    existing = (
        await db.execute(select(PaymentIntel).where(PaymentIntel.scan_id == scan.id))
    ).scalar_one_or_none()
    if existing is None:
        existing = PaymentIntel(scan_id=scan.id, complaint_id=scan.complaint_id)
        db.add(existing)

    existing.complaint_id = scan.complaint_id
    existing.payment_modes = modes
    existing.gateway_detected = gateway_identified
    existing.gateway_domain = gateway_domain
    existing.upi_ids = upi_ids
    existing.beneficiaries = beneficiaries
    existing.beneficiary_visible = beneficiary_visible
    existing.qr_beneficiary_visible = qr_beneficiary_visible
    existing.anonymous_payment_indicator = anon_ind
    existing.suspicious_payment_indicator = susp_ind
    existing.illegal_gateway_indicator = illegal_gw
    existing.red_flags = [f.model_dump() for f in flag_results]
    existing.red_flag_count = flag_count
    existing.applicable_weight = app_w
    existing.triggered_weight = trig_w
    existing.payment_risk_percentage = pct
    existing.explanation = explanation
    if not existing.verification_status:
        existing.verification_status = "Pending"

    if actor:
        await record_audit(
            db,
            actor=actor.name,
            actor_role=actor.role,
            action="analyze_payment_intel",
            entity_type="payment_intel",
            entity_id=str(scan.id),
            details={"payment_risk_percentage": pct, "red_flag_count": flag_count, "modes": modes},
        )
    await db.commit()
    await db.refresh(existing)

    return PaymentIntelResponse(
        scan_id=scan.id,
        domain=domain,
        payment_modes=modes,
        gateway_identified=gateway_identified,
        gateway_domain=gateway_domain,
        upi_ids=upi_ids,
        beneficiaries=beneficiaries,
        beneficiary_visible=beneficiary_visible,
        qr_beneficiary_visible=qr_beneficiary_visible,
        anonymous_payment_indicator=anon_ind,
        suspicious_payment_indicator=susp_ind,
        illegal_gateway_indicator=illegal_gw,
        number_of_red_flags=flag_count,
        applicable_weight=app_w,
        triggered_weight=trig_w,
        payment_risk_percentage=pct,
        red_flags=flag_results,
        explanation=explanation,
        verification_status=existing.verification_status,
    )
