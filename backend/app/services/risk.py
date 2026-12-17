"""Configurable YAML-driven risk engine, dual website classifier, and consolidated record builder."""

import ast
import json
import re
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.core.config import settings
from app.models.complaint import Complaint, Indicator
from app.models.governance import AuditLog, EvidenceRecord, RiskAssessment, Verification
from app.models.intelligence import CorrelationEdge, DomainIntel, PaymentIntel, WebsiteScan
from app.schemas.risk import (
    ConsolidatedRecordRow,
    EvaluatedRiskRule,
    OllamaClassifierOutput,
    RiskAssessmentOut,
    RiskRulesConfigPayload,
)
from app.services.audit import record_audit
from app.services.config_loader import load_yaml_config, save_yaml_config
from app.services.correlation import compute_lookalikes, normalize_domain_name
from app.services.domain_intel import evaluate_blacklist_status, get_or_refresh_domain_intel
from app.services.payments import analyze_scan_payment

_ALLOWED_AST_NODES = (
    ast.Expression,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.UnaryOp,
    ast.Not,
    ast.Compare,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
    ast.Is,
    ast.IsNot,
    ast.Name,
    ast.Load,
    ast.Constant,
    ast.List,
    ast.Tuple,
)


def safe_eval_condition(expr: str, ctx: dict[str, Any]) -> bool:
    """Safely evaluate a YAML boolean condition string against a context dict without raw eval()."""
    if not expr or expr.strip() == "True":
        return True
    if expr.strip() == "False":
        return False
    tree = ast.parse(expr, mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_AST_NODES):
            raise ValueError(f"Disallowed AST node in rule condition: {type(node).__name__}")

    def _eval(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return ctx.get(node.id)
        if isinstance(node, (ast.List, ast.Tuple)):
            return [_eval(elt) for elt in node.elts]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not bool(_eval(node.operand))
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                return all(bool(_eval(v)) for v in node.values)
            if isinstance(node.op, ast.Or):
                return any(bool(_eval(v)) for v in node.values)
        if isinstance(node, ast.Compare):
            left = _eval(node.left)
            for op, comp in zip(node.ops, node.comparators):
                right = _eval(comp)
                if isinstance(op, ast.Eq):
                    ok = left == right
                elif isinstance(op, ast.NotEq):
                    ok = left != right
                elif isinstance(op, ast.Lt):
                    ok = left is not None and right is not None and left < right
                elif isinstance(op, ast.LtE):
                    ok = left is not None and right is not None and left <= right
                elif isinstance(op, ast.Gt):
                    ok = left is not None and right is not None and left > right
                elif isinstance(op, ast.GtE):
                    ok = left is not None and right is not None and left >= right
                elif isinstance(op, ast.In):
                    ok = left in right if right is not None else False
                elif isinstance(op, ast.NotIn):
                    ok = left not in right if right is not None else True
                elif isinstance(op, ast.Is):
                    ok = left is right
                elif isinstance(op, ast.IsNot):
                    ok = left is not right
                else:
                    return False
                if not ok:
                    return False
                left = right
            return True
        return False

    return bool(_eval(tree))


def load_risk_rules_config() -> dict[str, Any]:
    return load_yaml_config("risk_rules.yaml")


def load_fraud_categories() -> list[dict[str, Any]]:
    try:
        cfg = load_yaml_config("fraud_categories.yaml")
        return list(cfg.get("categories", []) or [])
    except FileNotFoundError:
        return []


def map_risk_level(percentage: float, thresholds: dict[str, Any]) -> str:
    low_max = float(thresholds.get("low_max", 24))
    med_max = float(thresholds.get("medium_max", 49))
    high_max = float(thresholds.get("high_max", 74))
    crit_min = float(thresholds.get("critical_min", 75))
    if percentage >= crit_min:
        return "Critical"
    if percentage > med_max or percentage > high_max:
        if percentage <= high_max:
            return "High"
        return "Critical"
    if percentage > low_max:
        return "Medium"
    return "Low"


def recommend_action(risk_level: str, blacklist_status: str, has_failure: bool) -> str:
    """Compute non-final recommended action label from risk level & signals."""
    if risk_level == "Critical":
        return "Notice" if blacklist_status == "Confirmed Blacklisted" else "Block"
    if risk_level == "High":
        return "Notice" if blacklist_status == "Confirmed Blacklisted" else "Verify"
    if risk_level == "Medium":
        return "Verify"
    if has_failure:
        return "Verify"
    return "Monitor"


def evaluate_risk_rules(
    ctx: dict[str, Any],
    cfg: dict[str, Any],
    evidence_refs: dict[str, str],
) -> tuple[list[EvaluatedRiskRule], int, int, float, float, float, str]:
    """Evaluate all YAML risk rules against context dictionary.

    Returns (rules_out, triggered_count, applicable_count, triggered_weight, applicable_weight, percentage, level).
    """
    rules = list(cfg.get("rules", []) or [])
    thresholds = dict(cfg.get("thresholds", {}) or {})

    evaluated: list[EvaluatedRiskRule] = []
    applicable_weight = 0.0
    triggered_weight = 0.0
    applicable_count = 0
    triggered_count = 0

    for rule in rules:
        rid = str(rule["id"])
        cat = str(rule.get("category", "content"))
        desc = str(rule.get("description", rid))
        weight = float(rule.get("weight", 10))
        app_expr = str(rule.get("applicable_when", "True"))
        cond_expr = str(rule.get("condition", "False"))

        try:
            is_app = safe_eval_condition(app_expr, ctx)
        except Exception:
            is_app = False

        if is_app:
            try:
                is_trig = safe_eval_condition(cond_expr, ctx)
            except Exception:
                is_trig = False
            applicable_count += 1
            applicable_weight += weight
            if is_trig:
                triggered_count += 1
                triggered_weight += weight
                reason = f"Triggered: {desc} (condition: {cond_expr})"
            else:
                reason = f"Not triggered (condition not met: {cond_expr})"
        else:
            is_trig = False
            reason = f"Not applicable ({app_expr})"

        evaluated.append(
            EvaluatedRiskRule(
                id=rid,
                category=cat,
                description=desc,
                weight=weight,
                applicable=is_app,
                triggered=is_trig,
                reason=reason,
                evidence_ref=evidence_refs.get(rid) or evidence_refs.get(cat),
            )
        )

    percentage = (
        round((triggered_weight / applicable_weight) * 100.0, 1)
        if applicable_weight > 0
        else 0.0
    )
    level = map_risk_level(percentage, thresholds)
    return evaluated, triggered_count, applicable_count, triggered_weight, applicable_weight, percentage, level


def classify_website_rule_based(
    *,
    domain: str,
    title: str,
    visible_text: str,
    login_detected: bool,
    payment_modes: list[str],
    is_lookalike: bool,
    failure_reason: Optional[str],
    complaint_narrative: str = "",
) -> tuple[str, float, list[str]]:
    """Deterministic keyword + signal website type classifier over config/fraud_categories.yaml."""
    categories = load_fraud_categories()
    haystack = f"{domain} {title} {visible_text} {complaint_narrative}".lower()

    if failure_reason in {"captcha_bot_protection", "timeout", "domain_expired", "dns_failure"} and not visible_text.strip():
        return (
            "Suspicious / Undetermined",
            0.55,
            [f"Scan could not retrieve full content (failure: {failure_reason}); manual verification required."],
        )

    scores: list[tuple[str, float, list[str]]] = []
    for cat in categories:
        cname = str(cat.get("name", cat.get("id", "Other")))
        keywords = [str(k).lower() for k in (cat.get("keywords") or [])]
        hits = [kw for kw in keywords if kw in haystack]
        score = float(len(hits))

        # Domain/behaviour signal boosts
        if cname == "Fake Bank" and (is_lookalike and ("bank" in haystack or "netbanking" in haystack or "icici" in haystack or "sbi" in haystack)):
            score += 3.0
        if cname == "Crypto Scam" and ("Crypto" in payment_modes or "usdt" in haystack or "trc20" in haystack):
            score += 2.5
        if cname == "Phishing" and login_detected and ("kyc" in haystack or "otp" in haystack or "verify" in haystack):
            score += 1.5
        if cname == "Benign" and hits and not login_detected and "Crypto" not in payment_modes and "Gift Card / Voucher" not in payment_modes:
            score += 2.5

        if score > 0:
            scores.append((cname, score, hits))

    if not scores:
        return (
            "Suspicious / Undetermined",
            0.45,
            ["No category keywords matched strongly; flagged for analyst review."],
        )

    scores.sort(key=lambda x: -x[1])
    best_name, best_score, best_hits = scores[0]
    confidence = min(0.95, round(0.55 + 0.08 * min(best_score, 5.0), 2))
    reasons = [
        f"Rule-based classifier matched '{best_name}' (score {best_score:.1f}) via keywords: {', '.join(best_hits[:6]) or 'form/payment signals'}."
    ]
    return best_name, confidence, reasons


async def _post_ollama_classify(url: str, json_body: dict[str, Any]) -> httpx.Response:
    async with httpx.AsyncClient(timeout=float(settings.ollama_timeout_seconds)) as client:
        resp = await client.post(url, json=json_body)
        resp.raise_for_status()
        return resp


async def classify_website_with_ollama(
    *,
    domain: str,
    title: str,
    visible_text: str,
) -> tuple[Optional[OllamaClassifierOutput], Optional[str]]:
    """Request second-opinion JSON classification from local Ollama LLM."""
    cat_names = [str(c.get("name", "")) for c in load_fraud_categories()]
    prompt = (
        f"Classify this website for cybercrime triage into ONE of: {', '.join(cat_names)}.\n"
        f"Domain: {domain}\nTitle: {title}\nVisible Text:\n{visible_text[:2000]}\n\n"
        'Return ONLY valid JSON: {"website_type": "...", "confidence": 0.0-1.0, '
        '"explanation": "...", "evidence_quotes": ["..."]}.'
    )
    url = f"{settings.ollama_base_url.rstrip('/')}/api/generate"
    try:
        resp = await _post_ollama_classify(
            url,
            {
                "model": settings.ollama_model,
                "prompt": prompt,
                "format": "json",
                "stream": False,
                "options": {"temperature": 0.0},
            },
        )
        raw = str(resp.json().get("response", "")).strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw).strip()
        parsed = OllamaClassifierOutput.model_validate_json(raw)
        return parsed, None
    except (httpx.RequestError, httpx.HTTPStatusError) as exc:
        return None, f"Ollama unreachable: {type(exc).__name__}"
    except (ValidationError, json.JSONDecodeError, ValueError) as exc:
        return None, f"Ollama invalid JSON: {type(exc).__name__}"


def combine_classifications(
    rule_type: str,
    rule_conf: float,
    rule_reasons: list[str],
    llm_out: Optional[OllamaClassifierOutput],
    llm_err: Optional[str],
) -> dict[str, Any]:
    """Combine rule-based and LLM classifications, clearly showing agreement or disagreement."""
    if llm_out is None:
        return {
            "final_type": rule_type,
            "final_confidence": rule_conf,
            "agreement": "llm_unavailable",
            "fallback_used": True,
            "fallback_reason": llm_err or "Ollama unavailable",
            "reasoning": rule_reasons + [
                f"Local LLM unavailable ({llm_err or 'offline'}); using deterministic rule-based classifier only."
            ],
        }

    agree = llm_out.website_type.strip().lower() == rule_type.strip().lower()
    if agree:
        combined_conf = min(0.98, round((rule_conf + llm_out.confidence) / 2.0 + 0.05, 2))
        reasoning = rule_reasons + [
            f"Rule-based and Ollama LLM AGREE on '{rule_type}'.",
            f"LLM explanation: {llm_out.explanation}",
        ]
        return {
            "final_type": rule_type,
            "final_confidence": combined_conf,
            "agreement": "agree",
            "fallback_used": False,
            "fallback_reason": None,
            "reasoning": reasoning,
        }

    # Disagreement: prefer rule-based if higher confidence, surface disagreement clearly for human review
    chosen_type = rule_type if rule_conf >= llm_out.confidence else llm_out.website_type
    chosen_conf = round(max(rule_conf, llm_out.confidence) * 0.85, 2)
    reasoning = rule_reasons + [
        f"DISAGREEMENT: Rule-based predicted '{rule_type}' ({int(rule_conf*100)}%) vs Ollama LLM predicted '{llm_out.website_type}' ({int(llm_out.confidence*100)}%). Human verification required.",
        f"LLM explanation: {llm_out.explanation}",
    ]
    return {
        "final_type": chosen_type,
        "final_confidence": chosen_conf,
        "agreement": "disagree",
        "fallback_used": False,
        "fallback_reason": None,
        "reasoning": reasoning,
    }


def _to_assessment_out(row: RiskAssessment, scan: Optional[WebsiteScan] = None) -> RiskAssessmentOut:
    raw_rules = row.triggered_rules if isinstance(row.triggered_rules, list) else []
    rules = [EvaluatedRiskRule(**r) for r in raw_rules if isinstance(r, dict)]
    return RiskAssessmentOut(
        id=row.id,
        scan_id=row.scan_id,
        complaint_id=row.complaint_id,
        domain=row.domain,
        url=scan.original_url if scan else None,
        final_url=scan.final_url if scan else None,
        number_of_red_flags=row.red_flag_count,
        number_of_applicable_criteria=row.applicable_count,
        weighted_score=row.triggered_weight,
        applicable_weight=row.applicable_weight,
        red_flag_percentage=row.score_percentage,
        risk_level=row.risk_level,
        rules=rules,
        rule_based_type=row.rule_based_type,
        rule_based_confidence=row.rule_based_confidence,
        llm_type=row.llm_type,
        llm_confidence=row.llm_confidence,
        llm_explanation=row.llm_explanation,
        llm_evidence_quotes=list(row.llm_evidence_quotes or []),
        classifier_agreement=row.classifier_agreement,
        llm_fallback_used=row.llm_fallback_used,
        llm_fallback_reason=row.llm_fallback_reason,
        ai_website_type=row.ai_website_type,
        ai_confidence=row.ai_confidence,
        ai_reasoning=list(row.ai_reasoning or []),
        recommended_action=row.recommended_action,
        verification_status=row.verification_status,
        computed_at=row.computed_at,
    )


async def assess_scan_risk(
    db: AsyncSession,
    *,
    scan: WebsiteScan,
    use_llm: bool = True,
    actor: Optional[ActorContext] = None,
) -> RiskAssessmentOut:
    """Run full configurable risk assessment + dual website classification for a WebsiteScan."""
    parsed_url = urlparse(scan.final_url or scan.original_url)
    domain = normalize_domain_name(parsed_url.hostname or "")

    intel = await get_or_refresh_domain_intel(db, domain, force_refresh=False) if domain else None
    blacklist = await evaluate_blacklist_status(db, domain) if domain else None
    payment = await analyze_scan_payment(db, scan=scan)

    # Look-alike & correlation edges
    lookalikes = await compute_lookalikes(db) if domain else []
    is_lookalike = any(lk.suspect_domain == domain for lk in lookalikes)

    infra_edges = []
    if domain:
        infra_edges = list(
            (
                await db.execute(
                    select(CorrelationEdge).where(
                        CorrelationEdge.edge_type.in_(
                            {
                                "shared_ip",
                                "shared_nameserver",
                                "shared_ssl_cert",
                                "shared_registrar_pattern",
                                "redirect_or_page_link",
                            }
                        ),
                        (
                            (CorrelationEdge.source_node_id == f"domain:{domain}")
                            | (CorrelationEdge.target_node_id == f"domain:{domain}")
                        ),
                    )
                )
            )
            .scalars()
            .all()
        )

    linked_blacklisted_infra = False
    if infra_edges:
        neighbors = set()
        for e in infra_edges:
            if e.source_node_id != f"domain:{domain}" and e.source_node_id.startswith("domain:"):
                neighbors.add(e.source_node_id.split(":", 1)[1])
            if e.target_node_id != f"domain:{domain}" and e.target_node_id.startswith("domain:"):
                neighbors.add(e.target_node_id.split(":", 1)[1])
        for nb in neighbors:
            nb_bl = await evaluate_blacklist_status(db, nb)
            if nb_bl.status in {"Confirmed Blacklisted", "Reported"}:
                linked_blacklisted_infra = True
                break

    complaint_narrative = ""
    if scan.complaint_id:
        comp_obj = (
            await db.execute(select(Complaint).where(Complaint.id == scan.complaint_id))
        ).scalar_one_or_none()
        if comp_obj:
            complaint_narrative = comp_obj.crime_additional_info

    # Derived content signals
    vis_text = scan.visible_text or ""
    lower_all = f"{scan.page_title or ''} {vis_text}".lower()
    claims = list(scan.suspicious_claims or [])
    claim_cats = {str(c.get("category", "")) for c in claims}
    le = dict(scan.login_elements or {})
    pe = dict(scan.payment_elements or {})
    ci = dict(scan.contact_info or {})

    orig_host = normalize_domain_name(urlparse(scan.original_url).hostname or "")
    final_host = normalize_domain_name(urlparse(scan.final_url or "").hostname or "")
    hop_count = len(scan.redirect_chain or [])

    repeated_upi_max = 0
    for u in payment.upi_ids:
        cnt = (
            await db.execute(
                select(func.count(func.distinct(Indicator.complaint_id))).where(
                    Indicator.indicator_type == "upi",
                    Indicator.normalized_value == u.lower(),
                )
            )
        ).scalar_one()
        repeated_upi_max = max(repeated_upi_max, cnt)

    # Identify legitimate merchant/benign signals to avoid false positives on new small businesses
    is_benign_small_biz = bool(
        payment.gateway_identified
        and payment.beneficiary_visible
        and not claims
        and not is_lookalike
        and (blacklist is None or blacklist.status == "Not Found")
    )

    ctx: dict[str, Any] = {
        "has_domain": bool(domain),
        "has_domain_intel": intel is not None and intel.registrar is not None,
        "domain_status": intel.status if intel else None,
        "domain_age_days": intel.domain_age_days if intel else None,
        "privacy_protected": bool(intel.privacy_protected) if intel else False,
        "is_lookalike": is_lookalike,
        "shared_infra_edge_count": len(infra_edges),
        "blacklist_status": blacklist.status if blacklist else "Unknown",
        "ssl_valid": bool(intel.ssl_valid) if intel else False,
        "dns_history_changes": len(intel.history) if intel else 0,
        "has_scan": True,
        "scan_succeeded": scan.failure_reason is None and bool(scan.http_status == 200),
        "has_unrealistic_claims": bool(
            {"unrealistic_return", "unrealistic_discount"} & claim_cats
            or any(k in lower_all for k in ("300% weekly", "guaranteed profit", "double your money", "90% off"))
        ),
        "has_urgency_cues": bool(
            {"urgency_threat", "artificial_urgency"} & claim_cats
            or any(k in lower_all for k in ("ends in", "flash sale", "will be suspended", "urgent"))
        ),
        "fake_govt_or_bank_identity": (
            (is_lookalike or (domain not in {"icicibank.com", "onlinesbi.sbi", "tn.gov.in"}))
            and any(k in lower_all for k in ("icici", "sbi online", "netbanking", "govt", "tn skill mission"))
        ),
        "requests_sensitive_info": any(
            k in lower_all for k in ("atm pin", "otp", "cvv", "verify your pan", "card number")
        ),
        "suspicious_contact_details": any(
            k in lower_all for k in ("t.me/", "telegram", "wa.me/")
        ) or (bool(ci.get("handles")) and not payment.beneficiary_visible),
        "has_login_form_suspicious": bool(le.get("detected")) and not is_benign_small_biz,
        "inconsistent_branding": (
            is_lookalike
            or (bool(payment.upi_ids) and not payment.beneficiary_visible and bool(claims))
        ),
        "redirect_hop_count": hop_count,
        "cross_domain_redirect": bool(orig_host and final_host and orig_host != final_host),
        "content_similar_to_reported": (
            bool(claims) and any(k in lower_all for k in ("apex tn wealth", "quickjobs", "megadeals", "icici"))
        ),
        "has_payment_surface": bool(payment.payment_modes) or bool(pe.get("detected")),
        "payment_risk_percentage": payment.payment_risk_percentage,
        "has_payment_ids": bool(payment.upi_ids),
        "repeated_upi_complaints": repeated_upi_max,
        "previous_complaint_count": blacklist.previous_internal_complaint_count if blacklist else 0,
        "has_previous_takedown": bool(blacklist and blacklist.previous_action),
        "linked_to_blacklisted_infra": linked_blacklisted_infra,
    }

    evidence_refs = {
        "domain_infrastructure": f"/domains/{domain}/intel",
        "content": f"/investigation?scan_id={scan.id}",
        "payment": f"/scans/{scan.id}/payment",
        "correlation": f"/domains/{domain}/blacklist",
    }

    cfg = load_risk_rules_config()
    (
        evaluated_rules,
        trig_cnt,
        app_cnt,
        trig_w,
        app_w,
        percentage,
        risk_level,
    ) = evaluate_risk_rules(ctx, cfg, evidence_refs)

    # Dual website type classification
    rule_type, rule_conf, rule_reasons = classify_website_rule_based(
        domain=domain,
        title=scan.page_title or "",
        visible_text=vis_text,
        login_detected=bool(le.get("detected")),
        payment_modes=payment.payment_modes,
        is_lookalike=is_lookalike,
        failure_reason=scan.failure_reason,
        complaint_narrative=complaint_narrative,
    )

    llm_out: Optional[OllamaClassifierOutput] = None
    llm_err: Optional[str] = "LLM skipped by request"
    if use_llm:
        llm_out, llm_err = await classify_website_with_ollama(
            domain=domain,
            title=scan.page_title or "",
            visible_text=vis_text,
        )

    combined = combine_classifications(rule_type, rule_conf, rule_reasons, llm_out, llm_err)
    action = recommend_action(
        risk_level,
        blacklist.status if blacklist else "Unknown",
        has_failure=bool(scan.failure_reason),
    )

    existing = (
        await db.execute(select(RiskAssessment).where(RiskAssessment.scan_id == scan.id))
    ).scalar_one_or_none()
    if existing is None:
        existing = RiskAssessment(scan_id=scan.id, complaint_id=scan.complaint_id)
        db.add(existing)

    existing.complaint_id = scan.complaint_id
    existing.domain = domain
    existing.red_flag_count = trig_cnt
    existing.applicable_count = app_cnt
    existing.applicable_weight = app_w
    existing.triggered_weight = trig_w
    existing.score_percentage = percentage
    existing.risk_level = risk_level
    existing.triggered_rules = [r.model_dump() for r in evaluated_rules]
    existing.rule_based_type = rule_type
    existing.rule_based_confidence = rule_conf
    existing.llm_type = llm_out.website_type if llm_out else None
    existing.llm_confidence = llm_out.confidence if llm_out else None
    existing.llm_explanation = llm_out.explanation if llm_out else None
    existing.llm_evidence_quotes = list(llm_out.evidence_quotes) if llm_out else []
    existing.classifier_agreement = combined["agreement"]
    existing.llm_fallback_used = combined["fallback_used"]
    existing.llm_fallback_reason = combined["fallback_reason"]
    existing.ai_website_type = combined["final_type"]
    existing.ai_confidence = combined["final_confidence"]
    existing.ai_reasoning = combined["reasoning"]
    existing.recommended_action = action
    if not existing.verification_status:
        existing.verification_status = "Pending"

    if actor:
        await record_audit(
            db,
            actor=actor.name,
            actor_role=actor.role,
            action="assess_website_risk",
            entity_type="risk_assessment",
            entity_id=str(scan.id),
            details={
                "domain": domain,
                "risk_level": risk_level,
                "percentage": percentage,
                "ai_website_type": combined["final_type"],
                "llm_fallback_used": combined["fallback_used"],
                "recommended_action": action,
            },
        )
    await db.commit()
    await db.refresh(existing)
    return _to_assessment_out(existing, scan=scan)


async def build_consolidated_records(db: AsyncSession) -> list[ConsolidatedRecordRow]:
    """Assemble Section C consolidated investigative records joining assessment, scan, intel, payment, and verification."""
    rows = (
        await db.execute(
            select(RiskAssessment, WebsiteScan, Complaint, Verification)
            .outerjoin(WebsiteScan, WebsiteScan.id == RiskAssessment.scan_id)
            .outerjoin(Complaint, Complaint.id == RiskAssessment.complaint_id)
            .outerjoin(Verification, Verification.complaint_id == RiskAssessment.complaint_id)
            .order_by(RiskAssessment.score_percentage.desc(), RiskAssessment.id.desc())
        )
    ).all()

    out: list[ConsolidatedRecordRow] = []
    for assess, scan, comp, ver in rows:
        dom = assess.domain or ""
        intel = (
            await db.execute(select(DomainIntel).where(DomainIntel.domain == dom))
        ).scalar_one_or_none() if dom else None
        bl = await evaluate_blacklist_status(db, dom) if dom else None
        pay = (
            await db.execute(select(PaymentIntel).where(PaymentIntel.scan_id == scan.id))
        ).scalar_one_or_none() if scan else None
        ev_types = []
        if scan:
            ev_rows = (
                await db.execute(
                    select(EvidenceRecord.artifact_type).where(
                        EvidenceRecord.metadata_json.is_not(None)
                    )
                )
            ).all()
            if scan.screenshot_path:
                ev_types.append("screenshot")
            if scan.html_snapshot_path:
                ev_types.append("html_snapshot")
            if scan.redirect_chain:
                ev_types.append("redirect_chain")
            _ = ev_rows

        out.append(
            ConsolidatedRecordRow(
                assessment_id=assess.id,
                scan_id=scan.id if scan else None,
                complaint_id=comp.id if comp else None,
                complaint_ref=comp.complaint_ref if comp else None,
                url=scan.original_url if scan else dom,
                final_url=scan.final_url if scan else None,
                domain=dom,
                website_type=assess.ai_website_type,
                fraud_type=ver.final_category if ver and ver.final_category else assess.ai_website_type,
                blacklist_status=bl.status if bl else "Unknown",
                blacklist_source=bl.source if bl else None,
                domain_age_days=intel.domain_age_days if intel else None,
                hosting_ip=f"{intel.ip_address} ({intel.hosting_provider or 'Unknown'})" if intel and intel.ip_address else None,
                payment_mode=list(pay.payment_modes or []) if pay else [],
                payment_gateway=pay.gateway_detected if pay else None,
                anonymous_transfer=bool(pay.anonymous_payment_indicator) if pay else False,
                suspicious_payment=bool(pay.suspicious_payment_indicator) if pay else False,
                payment_red_flags=pay.red_flag_count if pay else 0,
                website_red_flags=assess.red_flag_count,
                red_flag_percentage=assess.score_percentage,
                risk_level=assess.risk_level,
                ai_confidence=assess.ai_confidence,
                evidence_available=ev_types,
                human_verification=ver.decision if ver else assess.verification_status,
                reviewer_remarks=ver.remarks if ver else None,
                action_recommended=assess.recommended_action,
                evidence_timestamp=scan.scanned_at if scan else assess.computed_at,
            )
        )
    return out


async def save_risk_rules_config(
    db: AsyncSession,
    *,
    payload: RiskRulesConfigPayload,
    actor: ActorContext,
) -> dict[str, Any]:
    """Validate and persist updated risk_rules.yaml with audit logging (admin only)."""
    data = payload.model_dump()
    save_yaml_config("risk_rules.yaml", data)
    await record_audit(
        db,
        actor=actor.name,
        actor_role=actor.role,
        action="update_risk_rules_config",
        entity_type="config",
        entity_id="risk_rules.yaml",
        details={"rule_count": len(payload.rules), "thresholds": payload.thresholds.model_dump()},
    )
    await db.commit()
    return data
