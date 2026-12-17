"""Infrastructure correlation across shared IP, NS, SSL cert, registrar+date pattern, and redirects."""

from collections import defaultdict
from datetime import date
from itertools import combinations
from typing import Any, Optional
from urllib.parse import urlparse

import networkx as nx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.models.complaint import Complaint, Indicator
from app.models.intelligence import Campaign, CorrelationEdge, DomainIntel, WebsiteScan
from app.schemas.intelligence import InfrastructureClusterOut, InfrastructureClustersResponse
from app.services.audit import record_audit
from app.services.config_loader import load_yaml_config
from app.services.correlation import normalize_domain_name
from app.services.domain_intel import get_or_refresh_domain_intel, load_intel_fixtures

INFRA_EDGE_TYPES = {
    "shared_ip",
    "shared_nameserver",
    "shared_ssl_cert",
    "shared_registrar_pattern",
    "redirect_or_page_link",
}


def _load_cdn_stoplist() -> dict[str, set[str]]:
    try:
        cfg = load_yaml_config("intel_sources.yaml")
    except FileNotFoundError:
        cfg = {}
    stop = cfg.get("cdn_and_hosting_stoplist", {}) or {}
    return {
        "nameservers": {str(x).strip().lower() for x in (stop.get("nameservers") or [])},
        "ips": {str(x).strip().lower() for x in (stop.get("ips") or [])},
        "asns": {str(x).strip().upper() for x in (stop.get("asns") or [])},
        "hosting_providers": {str(x).strip().lower() for x in (stop.get("hosting_providers") or [])},
    }


def _parse_iso_date(val: Optional[str]) -> Optional[date]:
    if not val:
        return None
    try:
        return date.fromisoformat(val[:10])
    except ValueError:
        return None


async def build_infrastructure_clusters(
    db: AsyncSession,
    *,
    actor: Optional[ActorContext] = None,
    seed_fixture_domains: bool = True,
) -> InfrastructureClustersResponse:
    """Discover infrastructure clusters across domains and report newly linked domains/complaints."""
    # Ensure DomainIntel exists for extracted/scanned domains and (if fixture mode) fixture domains
    target_domains: set[str] = set()
    ind_rows = (
        await db.execute(
            select(Indicator.normalized_value, Indicator.complaint_id).where(
                Indicator.indicator_type == "domain"
            )
        )
    ).all()
    domain_to_cids: dict[str, set[int]] = defaultdict(set)
    for dom_val, cid in ind_rows:
        norm = normalize_domain_name(dom_val)
        target_domains.add(norm)
        domain_to_cids[norm].add(cid)

    scans = list((await db.execute(select(WebsiteScan))).scalars().all())
    for sc in scans:
        h1 = normalize_domain_name(urlparse(sc.original_url).hostname or "")
        if h1:
            target_domains.add(h1)
            if sc.complaint_id:
                domain_to_cids[h1].add(sc.complaint_id)
        if sc.final_url:
            h2 = normalize_domain_name(urlparse(sc.final_url).hostname or "")
            if h2:
                target_domains.add(h2)
                if sc.complaint_id:
                    domain_to_cids[h2].add(sc.complaint_id)

    if seed_fixture_domains:
        fixtures = load_intel_fixtures().get("domains", {})
        for fdom in fixtures:
            target_domains.add(normalize_domain_name(fdom))

    for dom in sorted(target_domains):
        await get_or_refresh_domain_intel(db, dom, force_refresh=False)

    intel_rows = list((await db.execute(select(DomainIntel))).scalars().all())
    intel_by_dom = {normalize_domain_name(r.domain): r for r in intel_rows}
    stoplist = _load_cdn_stoplist()
    stoplist_skips: set[str] = set()

    # Track complaints already clustered by complaint_campaigns so we can report *additional* links
    existing_comp_campaigns = (
        await db.execute(
            select(Campaign).where(Campaign.cluster_kind == "complaint_campaign")
        )
    ).scalars().all()
    already_clustered_cids: set[int] = set()
    for cc in existing_comp_campaigns:
        for cid in cc.member_complaint_ids or []:
            already_clustered_cids.add(cid)

    comps_by_id = {
        c.id: c for c in (await db.execute(select(Complaint))).scalars().all()
    }

    infra_graph = nx.Graph()
    pending_edges: list[dict[str, Any]] = []

    def add_infra_edge(
        d1: str,
        d2: str,
        edge_type: str,
        reason: str,
        evidence: dict[str, Any],
        weight: float,
        confidence: float,
    ) -> None:
        n1, n2 = f"domain:{d1}", f"domain:{d2}"
        infra_graph.add_node(n1, domain=d1)
        infra_graph.add_node(n2, domain=d2)
        infra_graph.add_edge(n1, n2, weight=weight, edge_type=edge_type)
        pending_edges.append(
            {
                "source_node_id": n1,
                "target_node_id": n2,
                "edge_type": edge_type,
                "reason": reason,
                "evidence": evidence,
                "weight": weight,
                "confidence": confidence,
            }
        )

    # 1. Shared IP (skipping CDN/stoplisted IPs & providers)
    by_ip: dict[str, list[str]] = defaultdict(list)
    for dom, di in intel_by_dom.items():
        if not di.ip_address:
            continue
        ip_low = di.ip_address.strip().lower()
        prov_low = (di.hosting_provider or "").strip().lower()
        asn_up = (di.asn or "").strip().upper()
        if (
            di.cdn_proxy
            or ip_low in stoplist["ips"]
            or prov_low in stoplist["hosting_providers"]
            or asn_up in stoplist["asns"]
        ):
            stoplist_skips.add(f"IP {di.ip_address} ({di.hosting_provider or 'CDN/Proxy'})")
            continue
        by_ip[ip_low].append(dom)

    for ip_addr, doms in sorted(by_ip.items()):
        if len(doms) >= 2:
            for d1, d2 in combinations(sorted(doms), 2):
                add_infra_edge(
                    d1,
                    d2,
                    "shared_ip",
                    f"Both domains resolve to dedicated/shared server IP {ip_addr} ({intel_by_dom[d1].hosting_provider or 'unknown host'}).",
                    {"ip_address": ip_addr, "domains": sorted(doms)},
                    weight=0.85,
                    confidence=0.88,
                )

    # 2. Shared Nameserver (skipping CDN/stoplisted nameservers)
    by_ns: dict[str, list[str]] = defaultdict(list)
    for dom, di in intel_by_dom.items():
        for ns in di.nameservers or []:
            ns_low = str(ns).strip().lower()
            if ns_low in stoplist["nameservers"]:
                stoplist_skips.add(f"NS {ns_low}")
                continue
            by_ns[ns_low].append(dom)

    seen_ns_pairs: set[tuple[str, str]] = set()
    for ns_val, doms in sorted(by_ns.items()):
        unique_doms = sorted(set(doms))
        if len(unique_doms) >= 2:
            for d1, d2 in combinations(unique_doms, 2):
                pair = (d1, d2)
                if pair in seen_ns_pairs:
                    continue
                seen_ns_pairs.add(pair)
                add_infra_edge(
                    d1,
                    d2,
                    "shared_nameserver",
                    f"Both domains share authoritative nameserver {ns_val}.",
                    {"nameserver": ns_val, "domains": unique_doms},
                    weight=0.80,
                    confidence=0.86,
                )

    # 3. Shared SSL Certificate (serial or fingerprint, non-CDN)
    by_ssl: dict[str, list[str]] = defaultdict(list)
    for dom, di in intel_by_dom.items():
        if di.cdn_proxy:
            continue
        key = di.ssl_serial or di.ssl_fingerprint
        if key:
            by_ssl[key].append(dom)

    for cert_key, doms in sorted(by_ssl.items()):
        unique_doms = sorted(set(doms))
        if len(unique_doms) >= 2:
            for d1, d2 in combinations(unique_doms, 2):
                add_infra_edge(
                    d1,
                    d2,
                    "shared_ssl_cert",
                    f"Both domains present identical TLS certificate serial/fingerprint ({cert_key}, issuer {intel_by_dom[d1].ssl_issuer}).",
                    {
                        "ssl_serial": intel_by_dom[d1].ssl_serial,
                        "ssl_issuer": intel_by_dom[d1].ssl_issuer,
                        "domains": unique_doms,
                    },
                    weight=0.90,
                    confidence=0.92,
                )

    # 4. Shared Registrar + Creation-Date Pattern (within 7 days)
    by_reg: dict[str, list[tuple[str, date]]] = defaultdict(list)
    for dom, di in intel_by_dom.items():
        if not di.registrar or "unknown" in di.registrar.lower() or "nxdomain" in di.registrar.lower():
            continue
        dt = _parse_iso_date(di.created_date)
        if dt:
            by_reg[di.registrar].append((dom, dt))

    for reg, items in sorted(by_reg.items()):
        items.sort(key=lambda x: x[0])
        for (d1, dt1), (d2, dt2) in combinations(items, 2):
            diff = abs((dt1 - dt2).days)
            if diff <= 7:
                add_infra_edge(
                    d1,
                    d2,
                    "shared_registrar_pattern",
                    f"Registered via same registrar '{reg}' within {diff} day(s) ({dt1.isoformat()} & {dt2.isoformat()}).",
                    {
                        "registrar": reg,
                        "dates": [dt1.isoformat(), dt2.isoformat()],
                        "day_gap": diff,
                    },
                    weight=0.70,
                    confidence=0.76,
                )

    # 5. Redirect or Page Link relations from WebsiteScan
    seen_redirect_pairs: set[tuple[str, str]] = set()
    for sc in scans:
        orig_host = normalize_domain_name(urlparse(sc.original_url).hostname or "")
        final_host = normalize_domain_name(urlparse(sc.final_url or "").hostname or "")
        if orig_host and final_host and orig_host != final_host:
            pair = tuple(sorted((orig_host, final_host)))
            if pair not in seen_redirect_pairs:
                seen_redirect_pairs.add(pair)
                add_infra_edge(
                    orig_host,
                    final_host,
                    "redirect_or_page_link",
                    f"HTTP redirect chain from {orig_host} lands on {final_host}.",
                    {
                        "scan_id": sc.id,
                        "original_url": sc.original_url,
                        "final_url": sc.final_url,
                    },
                    weight=0.85,
                    confidence=0.94,
                )

    # Remove old infrastructure edges & infrastructure clusters only (preserving complaint_campaign!)
    await db.execute(
        delete(CorrelationEdge).where(CorrelationEdge.edge_type.in_(INFRA_EDGE_TYPES))
    )
    await db.execute(
        delete(Campaign).where(Campaign.cluster_kind == "infrastructure_cluster")
    )
    await db.flush()

    components = [
        sorted(comp) for comp in nx.connected_components(infra_graph) if len(comp) >= 2
    ]
    components.sort(key=lambda c: (-len(c), c[0]))

    clusters_out: list[InfrastructureClusterOut] = []
    node_to_cluster_id: dict[str, int] = {}
    total_domains_linked = 0
    additional_domains = 0
    additional_complaints: set[int] = set()

    for idx, comp_nodes in enumerate(components, start=1):
        doms = sorted(n.split(":", 1)[1] for n in comp_nodes)
        total_domains_linked += len(doms)
        linked_cids: set[int] = set()
        for d in doms:
            cids_for_d = domain_to_cids.get(d, set())
            if not cids_for_d:
                additional_domains += 1
            linked_cids |= cids_for_d

        for cid in linked_cids:
            if cid not in already_clustered_cids:
                additional_complaints.add(cid)

        districts = sorted({comps_by_id[cid].district for cid in linked_cids if cid in comps_by_id})
        subg = infra_graph.subgraph(comp_nodes)
        score = round(sum(d.get("weight", 0.5) for _, _, d in subg.edges(data=True)), 2)
        reasons = sorted({d.get("edge_type", "") for _, _, d in subg.edges(data=True)})
        summary = (
            f"Infrastructure cluster linking {len(doms)} domain(s) ({', '.join(doms)}) via "
            + ", ".join(r.replace("_", " ") for r in reasons)
            + "."
        )

        camp = Campaign(
            name=f"INFRA-{idx:02d}",
            cluster_kind="infrastructure_cluster",
            summary=summary,
            cluster_score=score,
            indicator_count=len(doms),
            complaint_count=len(linked_cids),
            districts=districts,
            member_complaint_ids=sorted(linked_cids),
            shared_indicators=[
                {"indicator_type": "domain", "normalized_value": d, "complaint_count": len(domain_to_cids.get(d, set()))}
                for d in doms
            ],
            shared_attributes={"domains": doms, "edge_types": reasons},
        )
        db.add(camp)
        await db.flush()

        for n in comp_nodes:
            node_to_cluster_id[n] = camp.id

        clusters_out.append(
            InfrastructureClusterOut(
                id=camp.id,
                name=camp.name,
                cluster_kind="infrastructure_cluster",
                summary=camp.summary,
                cluster_score=camp.cluster_score,
                domains=doms,
                complaint_count=len(linked_cids),
                districts=districts,
                shared_reasons=reasons,
            )
        )

    for edge in pending_edges:
        cid_cluster = node_to_cluster_id.get(edge["source_node_id"]) or node_to_cluster_id.get(
            edge["target_node_id"]
        )
        db.add(
            CorrelationEdge(
                source_node_id=edge["source_node_id"],
                target_node_id=edge["target_node_id"],
                edge_type=edge["edge_type"],
                reason=edge["reason"],
                evidence=edge["evidence"],
                weight=edge["weight"],
                confidence=edge["confidence"],
                campaign_id=cid_cluster,
            )
        )

    if actor:
        await record_audit(
            db,
            actor=actor.name,
            actor_role=actor.role,
            action="correlate_infrastructure",
            entity_type="infrastructure_clustering",
            entity_id="all",
            details={
                "cluster_count": len(clusters_out),
                "edge_count": len(pending_edges),
                "additional_domains_linked": additional_domains,
                "additional_complaints_linked": len(additional_complaints),
                "stoplist_skips": sorted(stoplist_skips),
            },
        )
    await db.commit()

    return InfrastructureClustersResponse(
        clusters=clusters_out,
        total_clusters=len(clusters_out),
        edge_count=len(pending_edges),
        additional_domains_linked=additional_domains,
        additional_complaints_linked=len(additional_complaints),
        stoplisted_cdn_skips=sorted(stoplist_skips),
    )
