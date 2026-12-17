"""Domain intelligence (fixture + guarded live mode), DNS/IP history, and blacklist lookup service."""

from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import ssl
import time
from typing import Any, Optional

import dns.resolver
from fastapi import HTTPException
import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.core.config import settings
from app.models.complaint import Complaint, Indicator
from app.models.intelligence import DomainIntel, KnownDomain
from app.schemas.intelligence import (
    BlacklistSourceMatch,
    BlacklistStatusResponse,
    DomainHistoryEntry,
    DomainHistoryResponse,
    DomainIntelResponse,
)
from app.services.audit import record_audit
from app.services.config_loader import load_yaml_config
from app.services.correlation import compute_lookalikes, normalize_domain_name

_live_rate_last: dict[str, float] = {}


def _load_intel_config() -> dict[str, Any]:
    try:
        return load_yaml_config("intel_sources.yaml")
    except FileNotFoundError:
        return {"mode": "fixture", "allow_live_intel_lookup": False, "fixture_file": "data/intel_fixtures.json"}


def _load_blacklist_config() -> dict[str, Any]:
    try:
        return load_yaml_config("blacklist_sources.yaml")
    except FileNotFoundError:
        return {"sources": []}


def load_intel_fixtures() -> dict[str, Any]:
    cfg = _load_intel_config()
    rel = str(cfg.get("fixture_file", "data/intel_fixtures.json"))
    candidates = [
        settings.data_path / Path(rel).name,
        Path(__file__).resolve().parents[3] / rel,
    ]
    for path in candidates:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    return {"domains": {}}


async def _fetch_live_domain_intel(domain: str, timeout_s: float) -> dict[str, Any]:
    """Passive RDAP, DNS, and TLS certificate inspection for public domains (only when allow_live_intel_lookup=true)."""
    a_records: list[str] = []
    aaaa_records: list[str] = []
    ns_records: list[str] = []
    mx_records: list[str] = []
    txt_records: list[str] = []

    resolver = dns.resolver.Resolver()
    resolver.lifetime = timeout_s
    for rtype, target in (
        ("A", a_records),
        ("AAAA", aaaa_records),
        ("NS", ns_records),
        ("MX", mx_records),
        ("TXT", txt_records),
    ):
        try:
            ans = resolver.resolve(domain, rtype)
            for rr in ans:
                target.append(str(rr).rstrip("."))
        except Exception:
            pass

    registrar: Optional[str] = None
    created_date: Optional[str] = None
    expiry_date: Optional[str] = None
    status_val: Optional[str] = None
    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            r = await client.get(f"https://rdap.org/domain/{domain}")
            if r.status_code == 200:
                rdap = r.json()
                status_list = rdap.get("status") or []
                status_val = ", ".join(status_list[:3]) if status_list else None
                for ev in rdap.get("events", []):
                    action = ev.get("eventAction")
                    if action == "registration":
                        created_date = str(ev.get("eventDate", ""))[:10]
                    elif action == "expiration":
                        expiry_date = str(ev.get("eventDate", ""))[:10]
                for ent in rdap.get("entities", []):
                    if "registrar" in (ent.get("roles") or []):
                        vcard = ent.get("vcardArray", [None, []])[1]
                        for item in vcard:
                            if len(item) >= 4 and item[0] == "fn":
                                registrar = str(item[3])
    except Exception:
        pass

    ssl_issuer: Optional[str] = None
    ssl_valid = False
    ssl_from: Optional[str] = None
    ssl_to: Optional[str] = None
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((domain, 443), timeout=timeout_s) as sock:
            with ctx.wrap_socket(sock, server_hostname=domain) as ssock:
                cert = ssock.getpeercert()
                if cert:
                    ssl_valid = True
                    issuer_parts = dict(x[0] for x in cert.get("issuer", ()))
                    ssl_issuer = issuer_parts.get("organizationName") or issuer_parts.get("commonName")
                    ssl_from = str(cert.get("notBefore", ""))[:24]
                    ssl_to = str(cert.get("notAfter", ""))[:24]
    except Exception:
        pass

    age_days: Optional[int] = None
    if created_date:
        try:
            dt = datetime.fromisoformat(created_date).replace(tzinfo=timezone.utc)
            age_days = max(0, (datetime.now(timezone.utc) - dt).days)
        except ValueError:
            pass

    return {
        "registrar": registrar or "Unknown (RDAP unavailable)",
        "created_date": created_date,
        "expiry_date": expiry_date,
        "domain_age_days": age_days,
        "status": status_val or "unknown",
        "abuse_email": None,
        "legal_email": None,
        "nameservers": ns_records,
        "mx_records": mx_records,
        "txt_records": txt_records,
        "ip_address": a_records[0] if a_records else None,
        "aaaa_records": aaaa_records,
        "asn": None,
        "hosting_provider": None,
        "cdn_proxy": False,
        "privacy_protected": False,
        "ssl_issuer": ssl_issuer,
        "ssl_valid_from": ssl_from,
        "ssl_valid_to": ssl_to,
        "ssl_valid": ssl_valid,
        "ssl_serial": None,
        "ssl_fingerprint": None,
        "history": [],
    }


def _to_domain_intel_response(row: DomainIntel) -> DomainIntelResponse:
    age = row.domain_age_days
    is_new = age is not None and age < 90
    hist_raw = row.history if isinstance(row.history, list) else []
    history = [
        DomainHistoryEntry(
            date=str(h.get("date", "")),
            ip_address=h.get("ip_address"),
            nameservers=list(h.get("nameservers") or []),
            note=str(h.get("note", "")),
        )
        for h in hist_raw
        if isinstance(h, dict)
    ]
    return DomainIntelResponse(
        domain=row.domain,
        registrar=row.registrar,
        created_date=row.created_date,
        expiry_date=row.expiry_date,
        domain_age_days=row.domain_age_days,
        is_newly_registered=is_new,
        status=row.status,
        abuse_email=row.abuse_email,
        legal_email=row.legal_email,
        dns_records=dict(row.dns_records or {}),
        nameservers=list(row.nameservers or []),
        mx_records=list(row.mx_records or []),
        txt_records=list(row.txt_records or []),
        aaaa_records=list(row.aaaa_records or []),
        ip_address=row.ip_address,
        asn=row.asn,
        hosting_provider=row.hosting_provider,
        cdn_proxy=row.cdn_proxy,
        privacy_protected=row.privacy_protected,
        ssl_issuer=row.ssl_issuer,
        ssl_valid_from=row.ssl_valid_from,
        ssl_valid_to=row.ssl_valid_to,
        ssl_valid=row.ssl_valid,
        ssl_serial=row.ssl_serial,
        ssl_fingerprint=row.ssl_fingerprint,
        history=history,
        source=row.source,
        is_simulated=row.is_simulated,
        simulated_label="Simulated fixture data" if row.is_simulated else None,
        lookup_mode=row.lookup_mode,
        retrieved_at=row.retrieved_at,
    )


async def get_or_refresh_domain_intel(
    db: AsyncSession,
    domain: str,
    *,
    force_refresh: bool = False,
    actor: Optional[ActorContext] = None,
) -> DomainIntelResponse:
    """Return cached domain intelligence or load from fixtures / guarded live lookup."""
    norm = normalize_domain_name(domain)
    cfg = _load_intel_config()
    mode = str(cfg.get("mode", "fixture")).lower()
    allow_live = bool(cfg.get("allow_live_intel_lookup", False))

    existing = (
        await db.execute(select(DomainIntel).where(DomainIntel.domain == norm))
    ).scalar_one_or_none()

    if existing and not force_refresh:
        return _to_domain_intel_response(existing)

    now = datetime.now(timezone.utc)
    fixtures = load_intel_fixtures().get("domains", {})

    if mode == "live":
        if not allow_live:
            raise HTTPException(
                status_code=403,
                detail="Live domain intelligence lookup is disabled (allow_live_intel_lookup=false in config/intel_sources.yaml).",
            )
        live_cfg = cfg.get("live_lookup", {}) or {}
        min_int = float(live_cfg.get("min_interval_seconds", 1.0))
        elapsed = time.monotonic() - _live_rate_last.get(norm, 0.0)
        if elapsed < min_int and norm in _live_rate_last:
            raise HTTPException(status_code=429, detail="Rate limit exceeded for live domain lookup.")
        _live_rate_last[norm] = time.monotonic()
        data = await _fetch_live_domain_intel(norm, timeout_s=float(live_cfg.get("timeout_seconds", 5.0)))
        is_simulated = False
        source_label = "Live RDAP / DNS / TLS"
        lookup_mode = "live"
    else:
        if norm not in fixtures:
            # Synthesize an unknown/unlisted simulated fixture rather than reaching the internet
            data = {
                "registrar": "Unknown (Not in offline fixtures)",
                "created_date": None,
                "expiry_date": None,
                "domain_age_days": None,
                "status": "unknown",
                "abuse_email": None,
                "legal_email": None,
                "nameservers": [],
                "mx_records": [],
                "txt_records": [],
                "ip_address": None,
                "aaaa_records": [],
                "asn": None,
                "hosting_provider": None,
                "cdn_proxy": False,
                "privacy_protected": False,
                "ssl_issuer": None,
                "ssl_valid_from": None,
                "ssl_valid_to": None,
                "ssl_valid": False,
                "ssl_serial": None,
                "ssl_fingerprint": None,
                "history": [],
            }
        else:
            data = fixtures[norm]
        is_simulated = True
        source_label = "Simulated Fixture (data/intel_fixtures.json)"
        lookup_mode = "fixture"

    dns_records = {
        "A": [data["ip_address"]] if data.get("ip_address") else [],
        "AAAA": list(data.get("aaaa_records") or []),
        "NS": list(data.get("nameservers") or []),
        "MX": list(data.get("mx_records") or []),
        "TXT": list(data.get("txt_records") or []),
    }

    if existing is None:
        existing = DomainIntel(domain=norm)
        db.add(existing)

    existing.registrar = data.get("registrar")
    existing.created_date = data.get("created_date")
    existing.expiry_date = data.get("expiry_date")
    existing.domain_age_days = data.get("domain_age_days")
    existing.status = data.get("status")
    existing.abuse_email = data.get("abuse_email")
    existing.legal_email = data.get("legal_email")
    existing.dns_records = dns_records
    existing.nameservers = list(data.get("nameservers") or [])
    existing.mx_records = list(data.get("mx_records") or [])
    existing.txt_records = list(data.get("txt_records") or [])
    existing.aaaa_records = list(data.get("aaaa_records") or [])
    existing.ip_address = data.get("ip_address")
    existing.asn = data.get("asn")
    existing.hosting_provider = data.get("hosting_provider")
    existing.cdn_proxy = bool(data.get("cdn_proxy", False))
    existing.privacy_protected = bool(data.get("privacy_protected", False))
    existing.ssl_issuer = data.get("ssl_issuer")
    existing.ssl_valid_from = data.get("ssl_valid_from")
    existing.ssl_valid_to = data.get("ssl_valid_to")
    existing.ssl_valid = bool(data.get("ssl_valid", False))
    existing.ssl_serial = data.get("ssl_serial")
    existing.ssl_fingerprint = data.get("ssl_fingerprint")
    existing.history = list(data.get("history") or [])
    existing.source = source_label
    existing.is_simulated = is_simulated
    existing.lookup_mode = lookup_mode
    existing.retrieved_at = now
    existing.updated_at = now

    if actor:
        await record_audit(
            db,
            actor=actor.name,
            actor_role=actor.role,
            action="lookup_domain_intel",
            entity_type="domain_intel",
            entity_id=norm,
            details={"mode": lookup_mode, "is_simulated": is_simulated, "refresh": force_refresh},
        )
    await db.commit()
    await db.refresh(existing)
    return _to_domain_intel_response(existing)


async def get_domain_history(db: AsyncSession, domain: str) -> DomainHistoryResponse:
    intel = await get_or_refresh_domain_intel(db, domain, force_refresh=False)
    return DomainHistoryResponse(
        domain=intel.domain,
        is_simulated=intel.is_simulated,
        simulated_label=intel.simulated_label,
        history=intel.history,
    )


async def evaluate_blacklist_status(db: AsyncSession, domain: str) -> BlacklistStatusResponse:
    """Check domain against configured blacklist_sources.yaml and local known_domains catalog."""
    norm = normalize_domain_name(domain)
    bl_cfg = _load_blacklist_config()
    sources = list(bl_cfg.get("sources", []) or [])

    kd = (
        await db.execute(select(KnownDomain).where(KnownDomain.domain == norm))
    ).scalar_one_or_none()

    comp_count = (
        await db.execute(
            select(func.count(func.distinct(Indicator.complaint_id))).where(
                Indicator.indicator_type == "domain",
                Indicator.normalized_value == norm,
            )
        )
    ).scalar_one()

    checks: list[BlacklistSourceMatch] = []
    highest_status = "Not Found"
    primary_source = "Configured Local Watchlists"
    primary_reason = "Domain did not match any configured threat list."
    primary_rel = "high"
    primary_date: Optional[str] = None
    previous_action: Optional[str] = None

    RANK = {
        "Confirmed Blacklisted": 4,
        "Reported": 3,
        "Suspected": 2,
        "Unknown": 1,
        "Not Found": 0,
    }

    def consider(status_val: str, src_id: str, src_name: str, src_type: str, rel: str, reason: str, dt: Optional[str] = None) -> None:
        nonlocal highest_status, primary_source, primary_reason, primary_rel, primary_date
        checks.append(
            BlacklistSourceMatch(
                source_id=src_id,
                source_name=src_name,
                source_type=src_type,
                reliability=rel,
                matched_status=status_val,
                reason=reason,
            )
        )
        if RANK[status_val] > RANK[highest_status]:
            highest_status = status_val
            primary_source = src_name
            primary_reason = reason
            primary_rel = rel
            if dt:
                primary_date = dt

    # 1. Check known_domains internal catalog
    if kd:
        if kd.status == "Blacklisted":
            consider(
                "Confirmed Blacklisted",
                "known_domains_catalog",
                kd.source,
                "internal",
                kd.reliability,
                kd.reason,
                kd.reported_date,
            )
        elif kd.status in {"Previously Reported", "Previously Actioned"}:
            if kd.status == "Previously Actioned":
                previous_action = "Previous Section 79(3)(b) / takedown action recorded"
            consider(
                "Reported",
                "known_domains_catalog",
                kd.source,
                "internal",
                kd.reliability,
                kd.reason,
                kd.reported_date,
            )
        elif kd.status == "Under Monitoring":
            consider(
                "Suspected",
                "known_domains_catalog",
                kd.source,
                "internal",
                kd.reliability,
                kd.reason,
                kd.reported_date,
            )
        elif kd.status == "Whitelisted/Benign":
            checks.append(
                BlacklistSourceMatch(
                    source_id="known_domains_catalog",
                    source_name=kd.source,
                    source_type="internal",
                    reliability=kd.reliability,
                    matched_status="Not Found",
                    reason=f"Allowlisted / benign entry: {kd.reason}",
                )
            )

    # 2. Check YAML configured sources
    for src in sources:
        if not src.get("enabled", False):
            continue
        src_id = str(src.get("id", "unknown_src"))
        src_name = str(src.get("name", src_id))
        src_type = str(src.get("type", "local_file"))
        rel = str(src.get("reliability", "medium"))

        if src_type == "authorised_feed":
            # External authorised feed cannot be queried when OFFLINE_MODE=true or unreachable -> Unknown
            consider(
                "Unknown",
                src_id,
                src_name,
                src_type,
                rel,
                "Authorised external feed enabled but unreachable in offline mode.",
            )
            continue

        confirmed = {normalize_domain_name(d) for d in (src.get("domains") or [])}
        reported = {normalize_domain_name(d) for d in (src.get("reported_domains") or [])}
        suspected = {normalize_domain_name(d) for d in (src.get("suspected_domains") or [])}

        if norm in confirmed:
            consider(
                "Confirmed Blacklisted",
                src_id,
                src_name,
                src_type,
                rel,
                str(src.get("description") or "Matched internal confirmed watchlist."),
            )
        elif norm in reported:
            consider(
                "Reported",
                src_id,
                src_name,
                src_type,
                rel,
                str(src.get("description") or "Matched local NCRP reported feed."),
            )
        elif norm in suspected:
            consider(
                "Suspected",
                src_id,
                src_name,
                src_type,
                rel,
                str(src.get("description") or "Matched local patrol suspected feed."),
            )
        else:
            checks.append(
                BlacklistSourceMatch(
                    source_id=src_id,
                    source_name=src_name,
                    source_type=src_type,
                    reliability=rel,
                    matched_status="Not Found",
                    reason="No match in this source.",
                )
            )

    # Related blacklisted domains (look-alikes or same blacklisted watchlist)
    related_blacklisted: set[str] = set()
    try:
        lookalikes = await compute_lookalikes(db)
        for lk in lookalikes:
            if lk.suspect_domain == norm and lk.target_source == "known_domain":
                related_blacklisted.add(lk.target_domain)
            elif lk.target_domain == norm:
                related_blacklisted.add(lk.suspect_domain)
    except Exception:
        pass

    return BlacklistStatusResponse(
        domain=norm,
        status=highest_status,
        source=primary_source,
        date=primary_date,
        category_or_reason=primary_reason,
        reliability=primary_rel,
        previous_internal_complaint_count=comp_count,
        previous_action=previous_action,
        related_blacklisted_domains=sorted(related_blacklisted),
        source_checks=checks,
    )
