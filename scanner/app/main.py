"""Isolated Playwright passive website scanner for CYBERTRACE.

Guardrails:
- Passive read-only navigation & DOM inspection only.
- Downloads disabled; never fills/submits forms or clicks buttons.
- SSRF protection validates every URL and redirect hop before fetching.
- No host mounts, no database credentials, no secrets.
"""

import asyncio
from datetime import datetime, timezone
import ipaddress
import os
import re
import socket
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse

from bs4 import BeautifulSoup
from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="CYBERTRACE Isolated Scanner", docs_url=None, redoc_url=None)

MOCK_SITES_HOST = os.getenv("MOCK_SITES_HOST", "mock-sites")
MOCK_SITES_PORT = int(os.getenv("MOCK_SITES_PORT", "80"))
MOCK_SITES_HTTP_FALLBACK = os.getenv("MOCK_SITES_HTTP_FALLBACK", "true").lower() == "true"

# Test domains served by the mock-sites service inside scanner_net
HOSTED_MOCK_DOMAINS: set[str] = {
    "invest-example.test",
    "invest-examples.test",
    "icici-verify-secure.test",
    "quickjobs-hiring.test",
    "mega-deals-shop.test",
    "shortlink.test",
    "protected-site.test",
    "slow-site.test",
    "city-library.test",
    "expired-site.test",
    "fresh-crypto-bonus.test",
    "new-bakery-orders.test",
    "tn-govt-jobs-portal.test",
    "tnjobs-apply.test",
    "icic1-verify-secure.test",
    "sbi-kyc-update.test",
    "chennai-megadeals.test",
    "madurai-megadeals.test",
    "apex-invest-tn.test",
}


class ClaimRule(BaseModel):
    phrase: str
    category: str


class ScanExecutionRequest(BaseModel):
    url: str
    timeout_ms: int = 6000
    max_redirects: int = 10
    max_page_bytes: int = 2_097_152
    max_text_length: int = 8000
    user_agent: str = "CYBERTRACE-PassiveScanner/1.0 (+TN-Police-Hackathon-2026; passive-read-only)"
    allow_external_scan: bool = False
    allowed_hosts: list[str] = Field(default_factory=list)
    suspicious_claims: list[ClaimRule] = Field(default_factory=list)


class ScanExecutionResponse(BaseModel):
    original_url: str
    final_url: Optional[str] = None
    protocol: str
    redirect_chain: list[dict[str, Any]] = Field(default_factory=list)
    http_status: Optional[int] = None
    scanned_at: str
    page_title: Optional[str] = None
    visible_text: Optional[str] = None
    meta_tags: dict[str, str] = Field(default_factory=dict)
    screenshot_b64: Optional[str] = None
    html_b64: Optional[str] = None
    login_elements: dict[str, Any] = Field(default_factory=dict)
    registration_elements: dict[str, Any] = Field(default_factory=dict)
    payment_elements: dict[str, Any] = Field(default_factory=dict)
    contact_info: dict[str, Any] = Field(default_factory=dict)
    suspicious_claims: list[dict[str, str]] = Field(default_factory=list)
    failure_reason: Optional[str] = None
    failure_detail: Optional[str] = None


class SSRFBlockedError(Exception):
    """Raised when a URL or redirect resolves to a forbidden or non-allowlisted target."""


class DNSResolutionError(Exception):
    """Raised when hostname resolution fails."""


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str.split("%")[0])
    except ValueError:
        return True
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_url_for_ssrf(
    url: str,
    *,
    allowed_hosts: set[str],
    allow_external_scan: bool,
    resolve_dns: bool = True,
) -> str:
    """Validate URL scheme, host allowlist, and resolved IP addresses before navigation."""
    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise SSRFBlockedError(f"Blocked disallowed URL scheme: '{scheme or 'empty'}'.")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise SSRFBlockedError("Blocked URL with missing hostname.")

    clean_host = host[4:] if host.startswith("www.") else host

    # Always block explicit IP literals in private/loopback/metadata ranges unless host literally allowlisted
    is_ip_literal = False
    try:
        ipaddress.ip_address(clean_host)
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False

    if is_ip_literal:
        if _is_forbidden_ip(clean_host):
            raise SSRFBlockedError(
                f"SSRF blocked: IP literal '{clean_host}' is in a private, loopback, link-local, or metadata range."
            )
        if not allow_external_scan and clean_host not in allowed_hosts:
            raise SSRFBlockedError(
                f"External IP scan blocked (allow_external_scan=false): '{clean_host}'."
            )
        return clean_host

    # Block common internal hostnames even if external scan is enabled
    if clean_host in {"localhost", "localhost.localdomain", "metadata.google.internal"} or clean_host.endswith(".internal") or clean_host.endswith(".local"):
        if clean_host not in allowed_hosts:
            raise SSRFBlockedError(f"SSRF blocked: internal hostname '{clean_host}'.")

    # If host is in scan_allowlist.yaml, permit local test routing (unless unhosted DNS test)
    if clean_host in allowed_hosts or host in allowed_hosts:
        return clean_host

    if not allow_external_scan:
        raise SSRFBlockedError(
            f"External scan blocked: '{clean_host}' is not in config/scan_allowlist.yaml (allow_external_scan=false)."
        )

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(clean_host, None)
        except socket.gaierror as exc:
            raise DNSResolutionError(f"DNS lookup failed for '{clean_host}': {exc}") from exc
        for info in infos:
            ip_val = info[4][0]
            if _is_forbidden_ip(ip_val):
                raise SSRFBlockedError(
                    f"SSRF blocked: '{clean_host}' resolved to forbidden IP '{ip_val}'."
                )

    return clean_host


def _strip_mock_port(url: str) -> str:
    if not url or MOCK_SITES_PORT == 80:
        return url
    parsed = urlparse(url)
    if parsed.port == MOCK_SITES_PORT and parsed.hostname in HOSTED_MOCK_DOMAINS:
        netloc = parsed.hostname
        return urlunparse(parsed._replace(netloc=netloc))
    return url


def _rewrite_for_mock_transport(url: str) -> str:
    """Route local allowlisted .test domains to the mock-sites container/port without changing host."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    clean_host = host[4:] if host.startswith("www.") else host
    if clean_host in HOSTED_MOCK_DOMAINS:
        scheme = "http" if MOCK_SITES_HTTP_FALLBACK else parsed.scheme
        netloc = clean_host if MOCK_SITES_PORT == 80 else f"{clean_host}:{MOCK_SITES_PORT}"
        return urlunparse(parsed._replace(scheme=scheme, netloc=netloc))
    return url


def _extract_dom_observations(
    html: str,
    visible_text: str,
    title: str,
    claim_rules: list[ClaimRule],
) -> dict[str, Any]:
    """Passively inspect HTML DOM and visible text without interacting with the page."""
    soup = BeautifulSoup(html, "html.parser")

    # Meta tags
    meta_tags: dict[str, str] = {}
    for tag in soup.find_all("meta"):
        key = tag.get("name") or tag.get("property")
        val = tag.get("content")
        if key and val:
            meta_tags[str(key).strip().lower()[:64]] = str(val).strip()[:300]

    # Login & Registration forms (DOM inspection only)
    forms = soup.find_all("form")
    password_inputs = soup.find_all("input", attrs={"type": re.compile(r"^password$", re.I)})
    login_details: list[str] = []
    reg_details: list[str] = []

    if password_inputs:
        login_details.append(f"{len(password_inputs)} password input field(s) detected")

    for form in forms:
        form_text = (form.get_text(" ", strip=True) or "").lower()
        input_names = " ".join(
            str(inp.get("name") or inp.get("placeholder") or "").lower()
            for inp in form.find_all("input")
        )
        combined = f"{form_text} {input_names}"
        if any(k in combined for k in ("password", "otp", "pin", "sign in", "login", "netbanking")):
            login_details.append("Form containing authentication/credential cues")
        if any(k in combined for k in ("register", "sign up", "create account", "new investor", "application")):
            reg_details.append("Registration / sign-up form detected")

    # Check headings near forms for registration
    for h in soup.find_all(["h1", "h2", "h3"]):
        ht = (h.get_text(" ", strip=True) or "").lower()
        if "register" in ht or "registration" in ht:
            reg_details.append(f"Heading: {h.get_text(' ', strip=True)[:80]}")

    # Payment indicators (UPI, QR images, Pay buttons, card fields, bank transfer, gift card)
    combined_text = f"{title}\n{visible_text}\n{html}"
    upi_matches = sorted(
        set(
            re.findall(
                r"\b[A-Za-z0-9._-]{2,64}@(?:upi|okaxis|okicici|oksbi|okhdfcbank|ybl|ibl|axl|paytm|icici|sbi)(?!(?:\.[A-Za-z0-9])|[\w-])",
                visible_text,
                flags=re.IGNORECASE,
            )
        )
    )

    qr_images: list[str] = []
    for img in soup.find_all("img"):
        alt = str(img.get("alt") or "")
        src = str(img.get("src") or "")
        if "qr" in alt.lower() or "qr" in src.lower() or ("upi" in alt.lower() and src.startswith("data:image")):
            qr_images.append(alt or "QR image element")

    pay_buttons: list[str] = []
    for btn in soup.find_all(["button", "a", "input"]):
        btxt = (btn.get_text(" ", strip=True) or str(btn.get("value") or "")).strip()
        if re.search(r"\b(pay now|pay via|make payment|checkout|send fee)\b", btxt, re.I):
            pay_buttons.append(btxt[:60])

    card_fields: list[str] = []
    for inp in soup.find_all("input"):
        attr_str = f"{inp.get('name', '')} {inp.get('placeholder', '')} {inp.get('id', '')}".lower()
        if any(k in attr_str for k in ("card", "cvv", "expiry", "cc_num")):
            card_fields.append(str(inp.get("name") or inp.get("placeholder") or "card_field"))

    lower_vis = visible_text.lower()
    bank_transfer_cues = [cue for cue in ("bank transfer", "neft", "imps", "rtgs", "ifsc") if cue in lower_vis]
    gift_card_cues = [cue for cue in ("gift card", "gift-card", "voucher") if cue in lower_vis]

    payment_detected = bool(
        upi_matches or qr_images or pay_buttons or card_fields or bank_transfer_cues or gift_card_cues
    )

    # Contact info
    phones = sorted(set(re.findall(r"(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}", visible_text)))
    emails = sorted(set(re.findall(r"\b[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,15}\b", visible_text)))
    handles = sorted(
        set(
            re.findall(
                r"(?:t\.me/[A-Za-z0-9_]{3,64}|wa\.me/\d{10,13}|@[A-Za-z0-9_.]{3,40})",
                visible_text,
            )
        )
    )
    # Remove UPI IDs & emails from generic @handles list
    email_upi_set = {e.lower() for e in emails} | {u.lower() for u in upi_matches}
    handles = [h for h in handles if h.lower() not in email_upi_set]

    # Suspicious claims from config
    claims_found: list[dict[str, str]] = []
    haystack = f"{title} {visible_text}".lower()
    seen_phrases: set[str] = set()
    for rule in claim_rules:
        p_low = rule.phrase.lower()
        if p_low in haystack and p_low not in seen_phrases:
            seen_phrases.add(p_low)
            claims_found.append({"phrase": rule.phrase, "category": rule.category})

    return {
        "meta_tags": meta_tags,
        "login_elements": {
            "detected": bool(login_details),
            "password_inputs": len(password_inputs),
            "form_count": len(forms),
            "details": sorted(set(login_details)),
        },
        "registration_elements": {
            "detected": bool(reg_details),
            "details": sorted(set(reg_details)),
        },
        "payment_elements": {
            "detected": payment_detected,
            "upi_ids": upi_matches,
            "qr_images": qr_images,
            "pay_buttons": sorted(set(pay_buttons)),
            "card_fields": sorted(set(card_fields)),
            "bank_transfer_cues": bank_transfer_cues,
            "gift_card_cues": gift_card_cues,
        },
        "contact_info": {
            "phones": phones,
            "emails": emails,
            "handles": handles,
        },
        "suspicious_claims": claims_found,
    }


def _classify_failure(
    http_status: Optional[int],
    title: str,
    visible_text: str,
) -> tuple[Optional[str], Optional[str]]:
    lower_all = f"{title} {visible_text}".lower()
    if any(k in lower_all for k in ("verify you are human", "recaptcha", "hcaptcha", "bot protection", "complete the captcha")):
        return "captcha_bot_protection", "Page returned a CAPTCHA / anti-bot challenge; scanner stopped passively."
    if http_status == 410 or "domain has expired" in lower_all or "domain registration expired" in lower_all:
        return "domain_expired", f"HTTP {http_status or ''} domain expired notice detected."
    if http_status == 451 or "not available in your region" in lower_all or "geo-blocked" in lower_all:
        return "geo_blocked", "Access restricted by geographic location (HTTP 451 / geo-block notice)."
    if http_status == 401:
        return "login_required", "Site returned HTTP 401 Unauthorized (login required)."
    if http_status == 403:
        return "access_denied", "Site returned HTTP 403 Forbidden (access denied)."
    if http_status is not None and http_status >= 404:
        return "page_unavailable", f"Site returned HTTP {http_status} error status."
    return None, None


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "cybertrace-scanner"}


@app.post("/internal/scan", response_model=ScanExecutionResponse)
async def execute_scan(req: ScanExecutionRequest) -> ScanExecutionResponse:
    import base64
    from playwright.async_api import Error as PlaywrightError
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError
    from playwright.async_api import async_playwright

    scanned_at = datetime.now(timezone.utc).isoformat()
    parsed_orig = urlparse(req.url)
    protocol = (parsed_orig.scheme or "http").lower()
    allowed_set = {h.strip().lower() for h in req.allowed_hosts if h.strip()}

    # 1. Pre-navigation SSRF & DNS validation
    try:
        validate_url_for_ssrf(
            req.url,
            allowed_hosts=allowed_set,
            allow_external_scan=req.allow_external_scan,
            resolve_dns=True,
        )
    except SSRFBlockedError as exc:
        return ScanExecutionResponse(
            original_url=req.url,
            protocol=protocol,
            scanned_at=scanned_at,
            failure_reason="ssrf_blocked",
            failure_detail=str(exc),
        )
    except DNSResolutionError as exc:
        return ScanExecutionResponse(
            original_url=req.url,
            protocol=protocol,
            scanned_at=scanned_at,
            failure_reason="dns_failure",
            failure_detail=str(exc),
        )

    # Resolve mock-sites host IP for Chromium host-resolver-rules
    try:
        mock_ip = socket.gethostbyname(MOCK_SITES_HOST)
    except socket.gaierror:
        mock_ip = "127.0.0.1"

    host_rules = ", ".join(f"MAP {dom} {mock_ip}" for dom in sorted(HOSTED_MOCK_DOMAINS))
    host_rules += ", MAP nonexistent-site.test ~NOTFOUND"

    redirect_chain: list[dict[str, Any]] = []
    ssrf_abort_reason: Optional[str] = None
    redirect_limit_hit = False

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                f"--host-resolver-rules={host_rules}",
            ],
        )
        context = await browser.new_context(
            accept_downloads=False,
            user_agent=req.user_agent,
            viewport={"width": 1280, "height": 800},
        )
        page = await context.new_page()
        page.on("download", lambda d: asyncio.create_task(d.cancel()))

        nav_hops = 0

        async def _route_handler(route) -> None:
            nonlocal ssrf_abort_reason, redirect_limit_hit, nav_hops
            request = route.request
            target_url = request.url

            # Skip data: URIs for inline SVG QR images
            if target_url.startswith("data:"):
                await route.continue_()
                return

            try:
                validate_url_for_ssrf(
                    target_url,
                    allowed_hosts=allowed_set,
                    allow_external_scan=req.allow_external_scan,
                    resolve_dns=True,
                )
            except (SSRFBlockedError, DNSResolutionError) as exc:
                ssrf_abort_reason = str(exc)
                await route.abort("accessdenied")
                return

            if request.is_navigation_request():
                nav_hops += 1
                if nav_hops > req.max_redirects + 1:
                    redirect_limit_hit = True
                    await route.abort("failed")
                    return

            rewritten = _rewrite_for_mock_transport(target_url)
            if rewritten != target_url:
                await route.continue_(url=rewritten)
            else:
                await route.continue_()

        def _on_response(resp) -> None:
            if resp.request.is_navigation_request():
                redirect_chain.append(
                    {
                        "url": _strip_mock_port(resp.url),
                        "status": resp.status,
                    }
                )

        await page.route("**/*", _route_handler)
        page.on("response", _on_response)

        try:
            nav_url = _rewrite_for_mock_transport(req.url)
            response = await page.goto(
                nav_url,
                wait_until="domcontentloaded",
                timeout=req.timeout_ms,
            )
            # Brief settle for static/banner rendering without interacting
            await page.wait_for_timeout(150)
        except PlaywrightTimeoutError:
            await browser.close()
            return ScanExecutionResponse(
                original_url=req.url,
                protocol=protocol,
                redirect_chain=redirect_chain,
                scanned_at=scanned_at,
                failure_reason="timeout",
                failure_detail=f"Page load timed out after {req.timeout_ms} ms.",
            )
        except PlaywrightError as exc:
            err_str = str(exc)
            await browser.close()
            if ssrf_abort_reason:
                return ScanExecutionResponse(
                    original_url=req.url,
                    protocol=protocol,
                    redirect_chain=redirect_chain,
                    scanned_at=scanned_at,
                    failure_reason="ssrf_blocked",
                    failure_detail=ssrf_abort_reason,
                )
            if redirect_limit_hit:
                return ScanExecutionResponse(
                    original_url=req.url,
                    protocol=protocol,
                    redirect_chain=redirect_chain,
                    scanned_at=scanned_at,
                    failure_reason="page_unavailable",
                    failure_detail=f"Exceeded maximum redirect limit ({req.max_redirects}).",
                )
            if "ERR_NAME_NOT_RESOLVED" in err_str:
                return ScanExecutionResponse(
                    original_url=req.url,
                    protocol=protocol,
                    redirect_chain=redirect_chain,
                    scanned_at=scanned_at,
                    failure_reason="dns_failure",
                    failure_detail="DNS resolution failed (ERR_NAME_NOT_RESOLVED).",
                )
            return ScanExecutionResponse(
                original_url=req.url,
                protocol=protocol,
                redirect_chain=redirect_chain,
                scanned_at=scanned_at,
                failure_reason="page_unavailable",
                failure_detail=err_str[:400],
            )

        if ssrf_abort_reason:
            await browser.close()
            return ScanExecutionResponse(
                original_url=req.url,
                protocol=protocol,
                redirect_chain=redirect_chain,
                scanned_at=scanned_at,
                failure_reason="ssrf_blocked",
                failure_detail=ssrf_abort_reason,
            )

        http_status = response.status if response else None
        final_url = _strip_mock_port(page.url)
        title = (await page.title()) or ""
        raw_html = await page.content()
        if len(raw_html.encode("utf-8", errors="ignore")) > req.max_page_bytes:
            raw_html = raw_html[: req.max_page_bytes]

        raw_text = await page.evaluate("() => document.body ? document.body.innerText : ''")
        visible_text = (raw_text or "").strip()[: req.max_text_length]

        screenshot_bytes = await page.screenshot(full_page=True, type="png")
        await browser.close()

    observations = _extract_dom_observations(
        raw_html, visible_text, title, req.suspicious_claims
    )
    failure_reason, failure_detail = _classify_failure(http_status, title, visible_text)

    return ScanExecutionResponse(
        original_url=req.url,
        final_url=final_url,
        protocol=protocol,
        redirect_chain=redirect_chain,
        http_status=http_status,
        scanned_at=scanned_at,
        page_title=title[:250],
        visible_text=visible_text,
        meta_tags=observations["meta_tags"],
        screenshot_b64=base64.b64encode(screenshot_bytes).decode("ascii"),
        html_b64=base64.b64encode(raw_html.encode("utf-8")).decode("ascii"),
        login_elements=observations["login_elements"],
        registration_elements=observations["registration_elements"],
        payment_elements=observations["payment_elements"],
        contact_info=observations["contact_info"],
        suspicious_claims=observations["suspicious_claims"],
        failure_reason=failure_reason,
        failure_detail=failure_detail,
    )
