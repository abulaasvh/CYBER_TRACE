"""Three-layer cyber indicator extraction service (Regex + English spaCy cleanup + Ollama LLM with fallback)."""

from functools import lru_cache
import json
import re
from typing import Any, Optional
import uuid

import httpx
from pydantic import ValidationError
import spacy
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.core.config import settings
from app.models.complaint import Complaint, Indicator
from app.schemas.extraction import (
    AnalyzeComplaintResult,
    AnalyzeResponse,
    OllamaExtractionOutput,
)
from app.services.audit import record_audit
from app.services.config_loader import load_yaml_config

# Well-known benign infrastructure / social / email domains that should not be
# flagged as standalone suspicious domains unless explicitly listed in blacklist config.
DEFAULT_BENIGN_DOMAINS: set[str] = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "icloud.com",
    "proton.me",
    "protonmail.com",
    "google.com",
    "youtube.com",
    "t.me",
    "telegram.me",
    "telegram.org",
    "wa.me",
    "whatsapp.com",
    "api.whatsapp.com",
    "instagram.com",
    "www.instagram.com",
    "facebook.com",
    "www.facebook.com",
    "fb.com",
    "razorpay.com",
    "rzp.io",
    "paytm.com",
    "paytm.me",
    "phonepe.com",
    "npci.org.in",
    "icicibank.com",
    "onlinesbi.sbi",
    "hdfcbank.com",
    "tn.gov.in",
}

KNOWN_UPI_SUFFIXES: set[str] = {
    "upi",
    "okaxis",
    "okicici",
    "oksbi",
    "okhdfcbank",
    "ybl",
    "ibl",
    "axl",
    "paytm",
    "apl",
    "icici",
    "sbi",
    "hdfcbank",
    "axisbank",
    "kotak",
    "barodampay",
    "fbl",
    "indus",
    "pingpay",
    "waaxis",
    "wahdfcbank",
    "waicici",
    "wasbi",
    "jio",
    "slice",
    "airtel",
}

TRAILING_PUNCT = ".,;:!?)'\"]}>"
LEADING_PUNCT = "('\"[{<"

# Regex patterns (Layer 1)
OBFUSCATED_URL_RE = re.compile(
    r"(?:https?|hxxps?)(?:\[:\]|:)//[^\s<>\"'`]+",
    re.IGNORECASE,
)
SCHEMELESS_URL_RE = re.compile(
    r"\b(?:[a-z0-9-]+(?:\[\.\]|\(dot\)|\.))+[a-z]{2,12}/[^\s<>\"'`]+",
    re.IGNORECASE,
)
PAYMENT_LINK_URL_RE = re.compile(
    r"(?:upi://pay\?[^\s<>\"']+|(?:https?|hxxps?)(?:\[:\]|:)//(?:rzp\.io|paytm\.me|phon\.pe|gpay\.app\.goo\.gl|pay\.[a-z0-9.-]+|payments\.[a-z0-9.-]+)/[^\s<>\"']*)",
    re.IGNORECASE,
)
TELEGRAM_URL_RE = re.compile(
    r"(?:(?:https?|hxxps?)(?:\[:\]|:)//)?(?:www\.)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]{3,64})",
    re.IGNORECASE,
)
TELEGRAM_HANDLE_RE = re.compile(
    r"(?:telegram|tg)\s*(?:id|channel|group|handle|username|:)?\s*(@[A-Za-z0-9_]{3,64})",
    re.IGNORECASE,
)
WHATSAPP_URL_RE = re.compile(
    r"(?:(?:https?|hxxps?)(?:\[:\]|:)//)?(?:wa\.me/|api\.whatsapp\.com/send\?phone=)(\+?[\d]{10,13})",
    re.IGNORECASE,
)
WHATSAPP_CONTEXT_PHONE_RE = re.compile(
    r"(?:whatsapp|wa)\s*(?:no|number|num|id)?\s*:?\s*((?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5})",
    re.IGNORECASE,
)
INSTAGRAM_URL_RE = re.compile(
    r"(?:(?:https?|hxxps?)(?:\[:\]|:)//)?(?:www\.)?instagram\.com/([A-Za-z0-9_.]{2,64})/?",
    re.IGNORECASE,
)
INSTAGRAM_HANDLE_RE = re.compile(
    r"(?:instagram|insta|ig)\s*(?:page|id|account|handle|profile|:)?\s*(@[A-Za-z0-9_.]{3,40})",
    re.IGNORECASE,
)
FACEBOOK_URL_RE = re.compile(
    r"(?:(?:https?|hxxps?)(?:\[:\]|:)//)?(?:www\.)?(?:facebook\.com|fb\.com)/([A-Za-z0-9_.-]{2,80})/?",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+(?:\[\.\]|\(dot\)|\.))+[A-Za-z]{2,15}\b",
    re.IGNORECASE,
)
UPI_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9._-]{2,64}@[A-Za-z0-9]{2,24})(?!(?:\.[A-Za-z0-9])|[\w-])",
    re.IGNORECASE,
)
PHONE_RE = re.compile(
    r"(?<![\d.\w-])((?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}|(?:\+?91[\s-]?)?[6-9]\d{9})(?![\d-])",
)
STANDALONE_DOMAIN_RE = re.compile(
    r"\b([a-z0-9-]+(?:\[\.\]|\(dot\)|\{dot\}|\.)+(?:test|com|in|org|net|co\.in|gov\.in|nic\.in|sbi|xyz|io|info|biz|online|site|app|live|shop|club|vip|top|me))\b",
    re.IGNORECASE,
)
ETH_WALLET_RE = re.compile(r"\b0x[a-fA-F0-9]{40}\b")
BTC_BECH32_RE = re.compile(r"\bbc1[a-z0-9]{25,62}\b")
TRON_WALLET_RE = re.compile(r"\bT[A-Za-z1-9]{33}\b")
QR_CUE_RE = re.compile(r"\b(?:qr\s*code|scan\s*qr|upi\s*qr|qr\s*link)\b", re.IGNORECASE)
MONEY_PREFIX_RE = re.compile(
    r"(?:rs\.?|inr|₹|rupees?|amount|lost|paid|fee|order|txn|utr|ref|id|pin|otp)\s*[:=-]?\s*$",
    re.IGNORECASE,
)


@lru_cache(maxsize=1)
def _get_spacy_nlp():
    """Load English spaCy model for cleanup and entity hints (never used for Tamil NLP)."""
    try:
        nlp = spacy.load("en_core_web_sm")
    except Exception:
        nlp = spacy.blank("en")
    if "entity_ruler" not in nlp.pipe_names:
        ruler = nlp.add_pipe("entity_ruler", before="ner" if "ner" in nlp.pipe_names else None)
        ruler.add_patterns(
            [
                {"label": "ORG", "pattern": [{"LOWER": "icici"}, {"LOWER": "bank"}]},
                {"label": "ORG", "pattern": [{"LOWER": "hdfc"}, {"LOWER": "bank"}]},
                {"label": "ORG", "pattern": [{"LOWER": "sbi"}]},
                {"label": "ORG", "pattern": [{"LOWER": "axis"}, {"LOWER": "bank"}]},
                {"label": "ORG", "pattern": [{"LOWER": "razorpay"}]},
                {"label": "ORG", "pattern": [{"LOWER": "paytm"}]},
                {"label": "ORG", "pattern": [{"LOWER": "phonepe"}]},
                {"label": "ORG", "pattern": [{"LOWER": "google"}, {"LOWER": "pay"}]},
            ]
        )
    return nlp


def _configured_watchlist_domains() -> set[str]:
    try:
        cfg = load_yaml_config("blacklist_sources.yaml")
    except FileNotFoundError:
        return set()
    domains: set[str] = set()
    for src in cfg.get("sources", []):
        for dom in src.get("domains", []) or []:
            domains.add(str(dom).strip().lower())
    return domains


def deobfuscate(raw: str) -> str:
    """Resolve common threat-intel obfuscations such as hxxp, [:], [.], (dot)."""
    text = raw.strip().strip(TRAILING_PUNCT).lstrip(LEADING_PUNCT)
    text = re.sub(r"^hxxps?", lambda m: "https" if m.group(0).lower().endswith("s") else "http", text, flags=re.IGNORECASE)
    text = text.replace("[:]//", "://")
    text = re.sub(r"\[\.\]|\(dot\)|\{dot\}|\[dot\]", ".", text, flags=re.IGNORECASE)
    return text.rstrip(TRAILING_PUNCT)


def extract_host_from_url(url_value: str) -> Optional[str]:
    clean = deobfuscate(url_value)
    match = re.match(r"^(?:https?://)?([^/?#:]+)", clean, flags=re.IGNORECASE)
    if not match:
        return None
    host = match.group(1).lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host or None


def normalize_indicator(indicator_type: str, raw_value: str) -> str:
    """Normalize extracted indicator value according to its type."""
    cleaned = deobfuscate(raw_value)
    if indicator_type == "url":
        if not re.match(r"^https?://", cleaned, flags=re.IGNORECASE):
            cleaned = f"https://{cleaned}"
        # Lowercase scheme and host while preserving path case
        parts = re.match(r"^(https?://)([^/?#]+)(.*)$", cleaned, flags=re.IGNORECASE)
        if parts:
            return f"{parts.group(1).lower()}{parts.group(2).lower()}{parts.group(3)}"
        return cleaned.lower()
    if indicator_type in {"domain", "email", "upi"}:
        return cleaned.lower()
    if indicator_type == "phone":
        digits = re.sub(r"\D", "", cleaned)
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        elif len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        return f"+91{digits}" if len(digits) == 10 else digits
    if indicator_type == "telegram":
        m = TELEGRAM_URL_RE.search(cleaned)
        if m:
            return f"t.me/{m.group(1).lower()}"
        return f"@{cleaned.lstrip('@').lower()}"
    if indicator_type == "whatsapp":
        digits = re.sub(r"\D", "", cleaned)
        if len(digits) == 10:
            digits = f"91{digits}"
        return f"wa.me/{digits}"
    if indicator_type == "instagram":
        m = INSTAGRAM_URL_RE.search(cleaned)
        if m:
            return f"instagram.com/{m.group(1).lower()}"
        return f"@{cleaned.lstrip('@').lower()}"
    if indicator_type == "facebook":
        m = FACEBOOK_URL_RE.search(cleaned)
        if m:
            return f"facebook.com/{m.group(1).lower()}"
        return cleaned.lower()
    if indicator_type == "payment_link":
        return cleaned.lower() if cleaned.lower().startswith("upi://") else cleaned
    if indicator_type == "crypto_wallet":
        return cleaned
    if indicator_type == "qr_mention":
        return "qr_code_payment_cue"
    return cleaned.lower()


def _overlaps(span: tuple[int, int], spans: list[tuple[int, int]]) -> bool:
    return any(span[0] < s[1] and s[0] < span[1] for s in spans)


def _add_candidate(
    store: dict[tuple[str, str], dict[str, Any]],
    *,
    indicator_type: str,
    raw_value: str,
    normalized_value: str,
    source: str,
    confidence: float,
    offset: Optional[tuple[int, int]] = None,
    context_note: Optional[str] = None,
) -> None:
    if not normalized_value:
        return
    key = (indicator_type, normalized_value)
    if key not in store:
        store[key] = {
            "indicator_type": indicator_type,
            "value": raw_value,
            "normalized_value": normalized_value,
            "source": source,
            "sources": [source],
            "offsets": [{"start": offset[0], "end": offset[1]}] if offset else [],
            "confidence": round(confidence, 3),
            "context_note": context_note,
        }
        return

    entry = store[key]
    if source not in entry["sources"]:
        entry["sources"].append(source)
    if confidence > entry["confidence"]:
        entry["confidence"] = round(confidence, 3)
        entry["source"] = source
        entry["value"] = raw_value
    if offset:
        span_dict = {"start": offset[0], "end": offset[1]}
        if span_dict not in entry["offsets"]:
            entry["offsets"].append(span_dict)
    if context_note and not entry["context_note"]:
        entry["context_note"] = context_note


def extract_regex_and_spacy(text: str) -> list[dict[str, Any]]:
    """Run Layer 1 (Regex) and Layer 2 (English spaCy cleanup/hints) on complaint narrative."""
    store: dict[tuple[str, str], dict[str, Any]] = {}
    watchlist_domains = _configured_watchlist_domains()

    payment_spans: list[tuple[int, int]] = []
    social_spans: list[tuple[int, int]] = []
    url_spans: list[tuple[int, int]] = []
    email_spans: list[tuple[int, int]] = []

    # 1. Payment links (upi://pay, rzp.io, paytm.me, etc.)
    for m in PAYMENT_LINK_URL_RE.finditer(text):
        raw = m.group(0).rstrip(TRAILING_PUNCT)
        end = m.start() + len(raw)
        payment_spans.append((m.start(), end))
        _add_candidate(
            store,
            indicator_type="payment_link",
            raw_value=raw,
            normalized_value=normalize_indicator("payment_link", raw),
            source="regex",
            confidence=0.95,
            offset=(m.start(), end),
            context_note="Direct payment link",
        )

    # 2. Social URLs & Handles (Telegram, WhatsApp, Instagram, Facebook)
    for m in TELEGRAM_URL_RE.finditer(text):
        raw = m.group(0).rstrip(TRAILING_PUNCT)
        end = m.start() + len(raw)
        social_spans.append((m.start(), end))
        _add_candidate(
            store,
            indicator_type="telegram",
            raw_value=raw,
            normalized_value=normalize_indicator("telegram", raw),
            source="regex",
            confidence=0.96,
            offset=(m.start(), end),
        )
    for m in TELEGRAM_HANDLE_RE.finditer(text):
        handle = m.group(1).rstrip(TRAILING_PUNCT)
        start = m.start(1)
        end = start + len(handle)
        social_spans.append((start, end))
        _add_candidate(
            store,
            indicator_type="telegram",
            raw_value=handle,
            normalized_value=normalize_indicator("telegram", handle),
            source="regex",
            confidence=0.88,
            offset=(start, end),
            context_note="Telegram handle from context",
        )

    for m in WHATSAPP_URL_RE.finditer(text):
        raw = m.group(0).rstrip(TRAILING_PUNCT)
        end = m.start() + len(raw)
        social_spans.append((m.start(), end))
        _add_candidate(
            store,
            indicator_type="whatsapp",
            raw_value=raw,
            normalized_value=normalize_indicator("whatsapp", m.group(1)),
            source="regex",
            confidence=0.96,
            offset=(m.start(), end),
        )
    for m in WHATSAPP_CONTEXT_PHONE_RE.finditer(text):
        raw = m.group(1).strip()
        start = m.start(1)
        end = start + len(raw)
        social_spans.append((start, end))
        _add_candidate(
            store,
            indicator_type="whatsapp",
            raw_value=raw,
            normalized_value=normalize_indicator("whatsapp", raw),
            source="regex",
            confidence=0.9,
            offset=(start, end),
            context_note="WhatsApp contact number",
        )

    for m in INSTAGRAM_URL_RE.finditer(text):
        raw = m.group(0).rstrip(TRAILING_PUNCT)
        end = m.start() + len(raw)
        social_spans.append((m.start(), end))
        _add_candidate(
            store,
            indicator_type="instagram",
            raw_value=raw,
            normalized_value=normalize_indicator("instagram", raw),
            source="regex",
            confidence=0.95,
            offset=(m.start(), end),
        )
    for m in INSTAGRAM_HANDLE_RE.finditer(text):
        handle = m.group(1).rstrip(TRAILING_PUNCT)
        start = m.start(1)
        end = start + len(handle)
        social_spans.append((start, end))
        _add_candidate(
            store,
            indicator_type="instagram",
            raw_value=handle,
            normalized_value=normalize_indicator("instagram", handle),
            source="regex",
            confidence=0.88,
            offset=(start, end),
            context_note="Instagram handle from context",
        )

    for m in FACEBOOK_URL_RE.finditer(text):
        raw = m.group(0).rstrip(TRAILING_PUNCT)
        end = m.start() + len(raw)
        social_spans.append((m.start(), end))
        _add_candidate(
            store,
            indicator_type="facebook",
            raw_value=raw,
            normalized_value=normalize_indicator("facebook", raw),
            source="regex",
            confidence=0.94,
            offset=(m.start(), end),
        )

    # 3. URLs (with scheme including obfuscated hxxp, and schemeless URLs with path)
    for m in OBFUSCATED_URL_RE.finditer(text):
        raw = m.group(0).rstrip(TRAILING_PUNCT)
        end = m.start() + len(raw)
        if _overlaps((m.start(), end), payment_spans) or _overlaps((m.start(), end), social_spans):
            continue
        url_spans.append((m.start(), end))
        norm_url = normalize_indicator("url", raw)
        _add_candidate(
            store,
            indicator_type="url",
            raw_value=raw,
            normalized_value=norm_url,
            source="regex",
            confidence=0.96,
            offset=(m.start(), end),
        )
        host = extract_host_from_url(norm_url)
        if host and (host not in DEFAULT_BENIGN_DOMAINS or host in watchlist_domains):
            _add_candidate(
                store,
                indicator_type="domain",
                raw_value=host,
                normalized_value=host,
                source="regex",
                confidence=0.93,
                offset=(m.start(), end),
                context_note="Host extracted from URL",
            )

    for m in SCHEMELESS_URL_RE.finditer(text):
        raw = m.group(0).rstrip(TRAILING_PUNCT)
        end = m.start() + len(raw)
        if (
            _overlaps((m.start(), end), payment_spans)
            or _overlaps((m.start(), end), social_spans)
            or _overlaps((m.start(), end), url_spans)
        ):
            continue
        url_spans.append((m.start(), end))
        norm_url = normalize_indicator("url", raw)
        _add_candidate(
            store,
            indicator_type="url",
            raw_value=raw,
            normalized_value=norm_url,
            source="regex",
            confidence=0.9,
            offset=(m.start(), end),
        )
        host = extract_host_from_url(norm_url)
        if host and (host not in DEFAULT_BENIGN_DOMAINS or host in watchlist_domains):
            _add_candidate(
                store,
                indicator_type="domain",
                raw_value=host,
                normalized_value=host,
                source="regex",
                confidence=0.88,
                offset=(m.start(), end),
                context_note="Host extracted from URL",
            )

    # 4. Emails (before UPI so email addresses are never misclassified as UPI)
    for m in EMAIL_RE.finditer(text):
        raw = m.group(0).rstrip(TRAILING_PUNCT)
        end = m.start() + len(raw)
        email_spans.append((m.start(), end))
        _add_candidate(
            store,
            indicator_type="email",
            raw_value=raw,
            normalized_value=normalize_indicator("email", raw),
            source="regex",
            confidence=0.95,
            offset=(m.start(), end),
        )

    # 5. UPI IDs (name@psp without dot in PSP)
    for m in UPI_RE.finditer(text):
        raw = m.group(1)
        start, end = m.start(1), m.end(1)
        if _overlaps((start, end), email_spans):
            continue
        suffix = raw.split("@", 1)[1].lower()
        # Accept known UPI suffixes or short alphabetic PSP handles without digits
        if suffix in KNOWN_UPI_SUFFIXES or (suffix.isalpha() and 2 <= len(suffix) <= 12):
            _add_candidate(
                store,
                indicator_type="upi",
                raw_value=raw,
                normalized_value=normalize_indicator("upi", raw),
                source="regex",
                confidence=0.95 if suffix in KNOWN_UPI_SUFFIXES else 0.85,
                offset=(start, end),
            )

    # 6. Standalone Domains (skip spans inside emails, social links, or benign domains)
    for m in STANDALONE_DOMAIN_RE.finditer(text):
        raw = m.group(1).rstrip(TRAILING_PUNCT)
        start, end = m.start(1), m.start(1) + len(raw)
        if (
            _overlaps((start, end), email_spans)
            or _overlaps((start, end), social_spans)
            or _overlaps((start, end), url_spans)
            or _overlaps((start, end), payment_spans)
        ):
            continue
        norm_dom = normalize_indicator("domain", raw)
        if norm_dom in DEFAULT_BENIGN_DOMAINS and norm_dom not in watchlist_domains:
            continue
        _add_candidate(
            store,
            indicator_type="domain",
            raw_value=raw,
            normalized_value=norm_dom,
            source="regex",
            confidence=0.9,
            offset=(start, end),
        )

    # 7. Crypto wallets & QR cues
    lower_text = text.lower()
    for m in ETH_WALLET_RE.finditer(text):
        _add_candidate(
            store,
            indicator_type="crypto_wallet",
            raw_value=m.group(0),
            normalized_value=m.group(0),
            source="regex",
            confidence=0.95,
            offset=(m.start(), m.end()),
            context_note="ERC-20 / EVM wallet address",
        )
    for m in BTC_BECH32_RE.finditer(text):
        _add_candidate(
            store,
            indicator_type="crypto_wallet",
            raw_value=m.group(0),
            normalized_value=m.group(0),
            source="regex",
            confidence=0.94,
            offset=(m.start(), m.end()),
            context_note="Bitcoin Bech32 wallet address",
        )
    if any(tok in lower_text for tok in ("usdt", "trc20", "tron", "crypto", "wallet")):
        for m in TRON_WALLET_RE.finditer(text):
            _add_candidate(
                store,
                indicator_type="crypto_wallet",
                raw_value=m.group(0),
                normalized_value=m.group(0),
                source="regex",
                confidence=0.9,
                offset=(m.start(), m.end()),
                context_note="TRON / USDT TRC-20 wallet address",
            )
    for m in QR_CUE_RE.finditer(text):
        _add_candidate(
            store,
            indicator_type="qr_mention",
            raw_value=m.group(0),
            normalized_value="qr_code_payment_cue",
            source="regex",
            confidence=0.75,
            offset=(m.start(), m.end()),
            context_note="QR payment cue mentioned in narrative",
        )

    # 8. Indian Phone numbers + Layer 2 English spaCy cleanup/hints
    nlp = _get_spacy_nlp()
    doc = nlp(text)
    spacy_false_positive_spans: list[tuple[int, int]] = []
    spacy_orgs: list[tuple[str, int, int]] = []
    for ent in doc.ents:
        if ent.label_ in {"MONEY", "TIME", "QUANTITY"}:
            spacy_false_positive_spans.append((ent.start_char, ent.end_char))
        elif ent.label_ == "DATE" and re.match(r"^\d{4}[-/]\d{2}[-/]\d{2}$", ent.text.strip()):
            spacy_false_positive_spans.append((ent.start_char, ent.end_char))
        elif ent.label_ in {"ORG", "PRODUCT"}:
            spacy_orgs.append((ent.text, ent.start_char, ent.end_char))

    for m in PHONE_RE.finditer(text):
        raw = m.group(1).strip()
        start, end = m.start(1), m.end(1)
        if _overlaps((start, end), social_spans):
            continue
        # Guard against amounts, UTRs, order IDs, or spaCy MONEY/DATE spans
        prefix_window = text[max(0, start - 20) : start]
        if MONEY_PREFIX_RE.search(prefix_window):
            continue
        if _overlaps((start, end), spacy_false_positive_spans):
            continue
        norm_phone = normalize_indicator("phone", raw)
        if not re.match(r"^\+91[6-9]\d{9}$", norm_phone):
            continue
        _add_candidate(
            store,
            indicator_type="phone",
            raw_value=raw,
            normalized_value=norm_phone,
            source="regex",
            confidence=0.92,
            offset=(start, end),
        )

    # Layer 2 (spaCy English entity hints): annotate nearby URL/domain/UPI indicators
    if spacy_orgs:
        for item in store.values():
            if item["indicator_type"] in {"url", "domain", "upi", "bank_phishing"} and item["offsets"]:
                first_off = item["offsets"][0]
                for org_text, org_start, org_end in spacy_orgs:
                    if abs(first_off["start"] - org_end) <= 60 or abs(org_start - first_off["end"]) <= 60:
                        if "nlp" not in item["sources"]:
                            item["sources"].append("nlp")
                        item["confidence"] = min(0.98, round(item["confidence"] + 0.02, 3))
                        if not item["context_note"]:
                            item["context_note"] = f"Near English entity ({org_text})"
                        break

    return list(store.values())


def _strip_json_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


async def _post_ollama_generate(url: str, json_body: dict[str, Any]) -> httpx.Response:
    """Execute HTTP POST against local Ollama generate endpoint."""
    async with httpx.AsyncClient(timeout=float(settings.ollama_timeout_seconds)) as client:
        resp = await client.post(url, json=json_body)
        resp.raise_for_status()
        return resp


async def extract_via_ollama(narrative: str) -> tuple[Optional[OllamaExtractionOutput], Optional[str]]:
    """Call local Ollama LLM requiring strict JSON matching OllamaExtractionOutput.

    Retries once on invalid JSON. Returns (output, error_reason).
    """
    system_prompt = (
        "You are a cybercrime indicator extractor for Tamil Nadu Police. "
        "Extract cyber indicators from the complaint text (including mixed Tamil/Tanglish/English). "
        "Return ONLY valid JSON matching: "
        '{"indicators": [{"indicator_type": "url|domain|email|phone|upi|telegram|whatsapp|instagram|facebook|payment_link|crypto_wallet|qr_mention", '
        '"raw_value": "...", "confidence": 0.0-1.0, "context_note": "..."}], "language_notes": "..."}.'
    )
    prompt = f"Extract indicators from this complaint narrative:\n\n{narrative}"
    url = f"{settings.ollama_base_url.rstrip('/')}/api/generate"

    last_error = "Ollama unavailable"
    for attempt in range(2):
        current_prompt = (
            prompt
            if attempt == 0
            else (
                f"{prompt}\n\nIMPORTANT: Your previous output was invalid JSON. "
                "Respond ONLY with raw valid JSON matching the exact schema."
            )
        )
        try:
            resp = await _post_ollama_generate(
                url,
                {
                    "model": settings.ollama_model,
                    "system": system_prompt,
                    "prompt": current_prompt,
                    "format": "json",
                    "stream": False,
                    "options": {"temperature": 0.0},
                },
            )
        except (httpx.RequestError, httpx.HTTPStatusError) as exc:
            return None, f"Ollama unreachable: {type(exc).__name__}"

        payload = resp.json()
        raw_response = str(payload.get("response", ""))
        try:
            parsed = OllamaExtractionOutput.model_validate_json(_strip_json_fences(raw_response))
            return parsed, None
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
            last_error = f"Ollama invalid JSON on attempt {attempt + 1}: {type(exc).__name__}"
            continue

    return None, last_error


def _find_offset_ci(text: str, needle: str) -> Optional[tuple[int, int]]:
    if not needle:
        return None
    idx = text.lower().find(needle.lower())
    if idx == -1:
        return None
    return (idx, idx + len(needle))


async def extract_for_complaint(
    narrative: str,
    *,
    use_llm: bool = True,
) -> tuple[list[dict[str, Any]], bool, Optional[str]]:
    """Run all three extraction layers and merge duplicates.

    Returns (indicators, fallback_used, fallback_reason).
    """
    candidates = extract_regex_and_spacy(narrative)
    store: dict[tuple[str, str], dict[str, Any]] = {
        (c["indicator_type"], c["normalized_value"]): c for c in candidates
    }

    fallback_used = False
    fallback_reason: Optional[str] = None

    if not use_llm:
        fallback_used = True
        fallback_reason = "LLM disabled; regex + English spaCy cleanup only"
    else:
        llm_out, err = await extract_via_ollama(narrative)
        if llm_out is None:
            fallback_used = True
            fallback_reason = err or "Ollama fallback triggered"
        else:
            watchlist_domains = _configured_watchlist_domains()
            for item in llm_out.indicators:
                norm = normalize_indicator(item.indicator_type, item.raw_value)
                if (
                    item.indicator_type == "domain"
                    and norm in DEFAULT_BENIGN_DOMAINS
                    and norm not in watchlist_domains
                ):
                    continue
                off = _find_offset_ci(narrative, item.raw_value)
                _add_candidate(
                    store,
                    indicator_type=item.indicator_type,
                    raw_value=item.raw_value,
                    normalized_value=norm,
                    source="llm",
                    confidence=item.confidence,
                    offset=off,
                    context_note=item.context_note or llm_out.language_notes,
                )

    ordered = sorted(
        store.values(),
        key=lambda x: (x["offsets"][0]["start"] if x["offsets"] else 999999, -x["confidence"]),
    )
    return ordered, fallback_used, fallback_reason


async def analyze_complaints(
    db: AsyncSession,
    *,
    complaint_ids: list[int],
    analyze_all: bool,
    use_llm: bool,
    actor: ActorContext,
) -> AnalyzeResponse:
    """Run extraction across selected complaints, store indicators, and record audit log."""
    if analyze_all or not complaint_ids:
        stmt = select(Complaint).order_by(Complaint.id.asc())
    else:
        stmt = select(Complaint).where(Complaint.id.in_(complaint_ids)).order_by(Complaint.id.asc())

    complaints = list((await db.execute(stmt)).scalars().all())
    if not complaints:
        return AnalyzeResponse(
            job_id=f"job-{uuid.uuid4().hex[:8]}",
            status="completed",
            analyzed_count=0,
            total_indicators=0,
            fallback_used=False,
            per_type_counts={},
            results=[],
        )

    per_type_totals: dict[str, int] = {}
    results: list[AnalyzeComplaintResult] = []
    any_fallback = False
    first_fallback_reason: Optional[str] = None
    total_indicators = 0
    llm_probe_failed_reason: Optional[str] = None

    for comp in complaints:
        # Avoid repeatedly waiting on Ollama timeout if it already failed in this batch
        effective_use_llm = use_llm and llm_probe_failed_reason is None
        extracted, fallback_used, fallback_reason = await extract_for_complaint(
            comp.crime_additional_info,
            use_llm=effective_use_llm,
        )
        if fallback_used and use_llm and llm_probe_failed_reason is None:
            llm_probe_failed_reason = fallback_reason
        if not effective_use_llm and use_llm and llm_probe_failed_reason:
            fallback_used = True
            fallback_reason = llm_probe_failed_reason

        if fallback_used:
            any_fallback = True
            if not first_fallback_reason:
                first_fallback_reason = fallback_reason

        mode = "regex_fallback" if fallback_used else "regex_nlp_llm"
        comp.extraction_mode = mode
        if comp.status == "New":
            comp.status = "Analyzed"

        await db.execute(delete(Indicator).where(Indicator.complaint_id == comp.id))

        comp_type_counts: dict[str, int] = {}
        for item in extracted:
            itype = item["indicator_type"]
            comp_type_counts[itype] = comp_type_counts.get(itype, 0) + 1
            per_type_totals[itype] = per_type_totals.get(itype, 0) + 1
            db.add(
                Indicator(
                    complaint_id=comp.id,
                    indicator_type=itype,
                    value=item["value"][:512],
                    normalized_value=item["normalized_value"][:512],
                    source=item["source"],
                    sources=item["sources"],
                    offsets=item["offsets"],
                    confidence=item["confidence"],
                    status_label="New",
                    context_note=item["context_note"],
                )
            )
            total_indicators += 1

        results.append(
            AnalyzeComplaintResult(
                complaint_id=comp.id,
                complaint_ref=comp.complaint_ref,
                indicator_count=len(extracted),
                extraction_mode=mode,
                fallback_used=fallback_used,
                fallback_reason=fallback_reason,
                per_type_counts=comp_type_counts,
            )
        )

    job_id = f"job-{uuid.uuid4().hex[:8]}"
    await record_audit(
        db,
        actor=actor.name,
        actor_role=actor.role,
        action="analyze_complaints",
        entity_type="extraction_job",
        entity_id=job_id,
        details={
            "analyzed_count": len(complaints),
            "total_indicators": total_indicators,
            "fallback_used": any_fallback,
            "fallback_reason": first_fallback_reason,
            "per_type_counts": per_type_totals,
        },
    )
    await db.commit()

    return AnalyzeResponse(
        job_id=job_id,
        status="completed_with_fallback" if any_fallback else "completed",
        analyzed_count=len(complaints),
        total_indicators=total_indicators,
        fallback_used=any_fallback,
        fallback_reason=first_fallback_reason,
        per_type_counts=per_type_totals,
        results=results,
    )
