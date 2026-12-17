"""Intelligence correlation, look-alike domain detection, graph builder, and NetworkX campaign clustering."""

from collections import defaultdict
import re
from typing import Any, Optional
import unicodedata

import networkx as nx
from rapidfuzz.distance import Levenshtein
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.models.complaint import Complaint, Indicator
from app.models.intelligence import Campaign, CorrelationEdge, DomainIntel, KnownDomain
from app.schemas.correlation import (
    CampaignOut,
    CampaignSharedIndicator,
    CorrelateResponse,
    DomainStatusResponse,
    GraphEdge,
    GraphNode,
    GraphResponse,
    LookalikeMatch,
    RelatedComplaintItem,
    RelatedComplaintsResponse,
)
from app.services.audit import record_audit
from app.services.config_loader import load_yaml_config

# Generic infrastructure/platform values that must NEVER create correlation nodes or edges
CORRELATION_STOPLIST: set[str] = {
    "whatsapp.com",
    "api.whatsapp.com",
    "wa.me",
    "instagram.com",
    "www.instagram.com",
    "t.me",
    "telegram.me",
    "telegram.org",
    "facebook.com",
    "www.facebook.com",
    "fb.com",
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "google.com",
    "youtube.com",
    "icicibank.com",
    "onlinesbi.sbi",
    "sbi.co.in",
    "hdfcbank.com",
    "axisbank.com",
    "indianbank.in",
    "tn.gov.in",
    "tnusrb.tn.gov.in",
    "tnpsc.gov.in",
    "npci.org.in",
    "paytm.com",
    "phonepe.com",
    "amazon.in",
    "flipkart.com",
    "qr_code_payment_cue",
}

INDICATOR_NODE_GROUP: dict[str, str] = {
    "upi": "payment_id",
    "payment_link": "payment_id",
    "crypto_wallet": "payment_id",
    "domain": "domain",
    "url": "url",
    "ip": "ip",
    "phone": "phone",
    "email": "email",
    "telegram": "handle",
    "whatsapp": "handle",
    "instagram": "handle",
    "facebook": "handle",
}

INDICATOR_EDGE_WEIGHT: dict[str, float] = {
    "payment_id": 1.0,
    "domain": 0.85,
    "url": 0.8,
    "ip": 0.75,
    "phone": 0.65,
    "email": 0.6,
    "handle": 0.55,
}

BAIT_WORDS: set[str] = {
    "secure",
    "login",
    "signin",
    "verify",
    "verification",
    "kyc",
    "update",
    "portal",
    "apply",
    "official",
    "support",
    "helpdesk",
    "pay",
    "online",
    "netbanking",
    "express",
    "claim",
    "reward",
    "rewards",
    "refresh",
    "alert",
    "alerts",
    "info",
    "india",
    "bank",
    "govt",
    "gov",
    "tn",
    "care",
    "service",
    "customer",
}

UNICODE_CONFUSABLES = str.maketrans(
    {
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "і": "i",
        "у": "y",
        "х": "x",
        "к": "k",
        "м": "m",
        "т": "t",
        "в": "b",
        "н": "h",
        "α": "a",
        "ε": "e",
        "ο": "o",
        "ρ": "p",
        "ι": "i",
    }
)


def normalize_domain_name(domain: str) -> str:
    clean = domain.strip().lower().rstrip(".")
    if clean.startswith("www."):
        clean = clean[4:]
    return clean


def _split_domain_label_tld(domain: str) -> tuple[str, str]:
    clean = normalize_domain_name(domain)
    multi_tlds = (".co.in", ".gov.in", ".nic.in", ".org.in", ".ac.in", ".tn.gov.in")
    for suffix in multi_tlds:
        if clean.endswith(suffix):
            return clean[: -len(suffix)], suffix.lstrip(".")
    if "." in clean:
        idx = clean.rfind(".")
        return clean[:idx], clean[idx + 1 :]
    return clean, ""


def _homoglyph_variants(text: str) -> set[str]:
    """Generate normalized homoglyph variants (0/o, 1/l/i, 3/e, 5/s, rn/m, vv/w, Cyrillic)."""
    nfkc = unicodedata.normalize("NFKC", text).lower().translate(UNICODE_CONFUSABLES)
    base = (
        nfkc.replace("0", "o")
        .replace("3", "e")
        .replace("5", "s")
        .replace("4", "a")
        .replace("8", "b")
        .replace("rn", "m")
        .replace("vv", "w")
    )
    return {base.replace("1", "l"), base.replace("1", "i")}


def _strip_bait_tokens(label: str) -> tuple[list[str], str]:
    tokens = [t for t in re.split(r"[-_.]+", label.lower()) if t]
    core_tokens = [t for t in tokens if t not in BAIT_WORDS]
    return tokens, "".join(core_tokens)


def load_protected_brands() -> list[dict[str, str]]:
    try:
        cfg = load_yaml_config("protected_brands.yaml")
        return list(cfg.get("brands", []) or [])
    except FileNotFoundError:
        return []


def compare_domains_lookalike(
    suspect_domain: str,
    target_domain: str,
    *,
    target_source: str,
    brand_or_status: str,
) -> Optional[LookalikeMatch]:
    """Evaluate whether suspect_domain mimics target_domain via edit distance, homoglyphs, TLD swap, or bait tokens."""
    suspect = normalize_domain_name(suspect_domain)
    target = normalize_domain_name(target_domain)
    if not suspect or not target or suspect == target:
        return None
    if suspect in CORRELATION_STOPLIST:
        return None

    s_label, s_tld = _split_domain_label_tld(suspect)
    t_label, t_tld = _split_domain_label_tld(target)
    if len(s_label) < 4 or len(t_label) < 3:
        return None

    s_variants = _homoglyph_variants(s_label)
    t_variants = _homoglyph_variants(t_label)

    # 1. Exact TLD swap (e.g. icicibank.xyz vs icicibank.com)
    if s_label == t_label and s_tld != t_tld:
        return LookalikeMatch(
            suspect_domain=suspect,
            target_domain=target,
            target_source=target_source,
            brand_or_status=brand_or_status,
            techniques=["tld_swap"],
            similarity_score=0.95,
            edit_distance=0,
            reason=f"TLD swap mimicking {target} (.{t_tld} -> .{s_tld}).",
        )

    # 2. Homoglyph + Levenshtein on full label
    best_dist = min(
        Levenshtein.distance(sv, tv) for sv in s_variants for tv in t_variants
    )
    max_len = max(len(s_label), len(t_label))
    raw_dist = Levenshtein.distance(s_label, t_label)
    similarity = 1.0 - (best_dist / max_len)
    homoglyph_changed = any(sv != s_label for sv in s_variants)

    techniques: list[str] = []
    if homoglyph_changed and best_dist < raw_dist:
        techniques.append("homoglyph_substitution")
    if best_dist == 0 and homoglyph_changed:
        techniques.append("exact_homoglyph_match")
        if s_tld != t_tld:
            techniques.append("tld_swap")
        return LookalikeMatch(
            suspect_domain=suspect,
            target_domain=target,
            target_source=target_source,
            brand_or_status=brand_or_status,
            techniques=techniques,
            similarity_score=0.96,
            edit_distance=raw_dist,
            reason=f"Homoglyph character substitution mimicking {target}.",
        )

    if best_dist <= 2 and similarity >= 0.82 and len(s_label) >= 5 and len(t_label) >= 5:
        techniques.append("levenshtein_edit_distance")
        if s_tld != t_tld:
            techniques.append("tld_swap")
        return LookalikeMatch(
            suspect_domain=suspect,
            target_domain=target,
            target_source=target_source,
            brand_or_status=brand_or_status,
            techniques=techniques,
            similarity_score=round(similarity, 3),
            edit_distance=best_dist,
            reason=f"Edit distance {best_dist} (similarity {similarity:.2f}) from {target}.",
        )

    # 3. Hyphen / bait-word insertion (e.g. icici-verify-secure.test vs icicibank.com, sbi-kyc-update.test vs sbi.co.in)
    s_tokens, s_core = _strip_bait_tokens(s_label)
    _, t_core = _strip_bait_tokens(t_label)
    bait_used = [t for t in s_tokens if t in BAIT_WORDS]
    if "-" in s_label and (bait_used or len(s_tokens) >= 2):
        s_token_variants: set[str] = set()
        for tok in s_tokens:
            if tok not in BAIT_WORDS:
                s_token_variants.update(_homoglyph_variants(tok))
        if s_core:
            s_token_variants.update(_homoglyph_variants(s_core))

        t_candidates = {t_label, t_core}
        if t_label.endswith("bank") and len(t_label) > 6:
            t_candidates.add(t_label[:-4])  # icicibank -> icici, hdfcbank -> hdfc, axisbank -> axis
        if t_label.startswith("online") and len(t_label) > 8:
            t_candidates.add(t_label[6:])  # onlinesbi -> sbi
        t_candidates = {c for c in t_candidates if len(c) >= 3}

        for tc in t_candidates:
            for sv in s_token_variants:
                if len(sv) < 3:
                    continue
                if sv == tc:
                    techs = ["hyphen_word_insertion"]
                    if any(sv_raw != sv for sv_raw in s_tokens if sv_raw not in BAIT_WORDS):
                        pass
                    if homoglyph_changed:
                        techs.append("homoglyph_substitution")
                    return LookalikeMatch(
                        suspect_domain=suspect,
                        target_domain=target,
                        target_source=target_source,
                        brand_or_status=brand_or_status,
                        techniques=techs,
                        similarity_score=0.91 if not homoglyph_changed else 0.89,
                        edit_distance=best_dist,
                        reason=(
                            f"Hyphen/bait keyword insertion ({', '.join(bait_used) or 'segmented'}) "
                            f"containing brand token '{tc}' from {target}."
                        ),
                    )
                if len(sv) >= 5 and len(tc) >= 5:
                    d = Levenshtein.distance(sv, tc)
                    sim = 1.0 - d / max(len(sv), len(tc))
                    if d <= 1 and sim >= 0.82:
                        return LookalikeMatch(
                            suspect_domain=suspect,
                            target_domain=target,
                            target_source=target_source,
                            brand_or_status=brand_or_status,
                            techniques=["hyphen_word_insertion", "levenshtein_edit_distance"],
                            similarity_score=round(sim, 3),
                            edit_distance=d,
                            reason=(
                                f"Hyphen/bait keyword insertion around '{sv}' (edit distance {d} from '{tc}' in {target})."
                            ),
                        )

    return None


async def lookup_domain_status(db: AsyncSession, domain: str) -> DomainStatusResponse:
    """Look up domain status in local intelligence DB, defaulting to New."""
    norm = normalize_domain_name(domain)
    kd = (
        await db.execute(select(KnownDomain).where(KnownDomain.domain == norm))
    ).scalar_one_or_none()

    # Count distinct complaints & districts mentioning this domain
    ind_rows = (
        await db.execute(
            select(Complaint.id, Complaint.district)
            .join(Indicator, Indicator.complaint_id == Complaint.id)
            .where(
                Indicator.indicator_type == "domain",
                Indicator.normalized_value == norm,
            )
        )
    ).all()
    distinct_cids = {cid for cid, _ in ind_rows}
    districts = sorted({d for _, d in ind_rows})

    if kd:
        return DomainStatusResponse(
            domain=norm,
            status=kd.status,
            source=kd.source,
            reported_date=kd.reported_date,
            reason=kd.reason,
            reliability=kd.reliability,
            complaint_count=len(distinct_cids),
            districts=districts,
        )

    return DomainStatusResponse(
        domain=norm,
        status="New",
        source="Local Intelligence Catalog",
        reported_date=None,
        reason="Domain has not been previously recorded in the local intelligence catalog.",
        reliability="unverified",
        complaint_count=len(distinct_cids),
        districts=districts,
    )


async def compute_lookalikes(db: AsyncSession) -> list[LookalikeMatch]:
    """Compare extracted domains against known non-benign domains and protected_brands.yaml."""
    brands = load_protected_brands()
    known_rows = (await db.execute(select(KnownDomain))).scalars().all()
    non_benign_known = [
        k for k in known_rows if k.status not in {"Whitelisted/Benign", "Benign"}
    ]

    dom_rows = (
        await db.execute(
            select(Indicator.normalized_value, Indicator.complaint_id)
            .where(Indicator.indicator_type == "domain")
        )
    ).all()
    domain_complaints: dict[str, set[int]] = defaultdict(set)
    for val, cid in dom_rows:
        domain_complaints[normalize_domain_name(val)].add(cid)

    matches: list[LookalikeMatch] = []
    seen_pairs: set[tuple[str, str]] = set()

    for suspect in sorted(domain_complaints.keys()):
        if suspect in CORRELATION_STOPLIST:
            continue
        cnt = len(domain_complaints[suspect])

        for kd in non_benign_known:
            m = compare_domains_lookalike(
                suspect,
                kd.domain,
                target_source="known_domain",
                brand_or_status=kd.status,
            )
            if m and (m.suspect_domain, m.target_domain) not in seen_pairs:
                m.complaint_count = cnt
                matches.append(m)
                seen_pairs.add((m.suspect_domain, m.target_domain))

        for brand in brands:
            b_dom = str(brand.get("domain", ""))
            b_name = str(brand.get("brand_name", b_dom))
            m = compare_domains_lookalike(
                suspect,
                b_dom,
                target_source="protected_brand",
                brand_or_status=b_name,
            )
            if m and (m.suspect_domain, m.target_domain) not in seen_pairs:
                m.complaint_count = cnt
                matches.append(m)
                seen_pairs.add((m.suspect_domain, m.target_domain))

    matches.sort(key=lambda x: (-x.similarity_score, -x.complaint_count, x.suspect_domain))
    return matches


async def rebuild_correlations(
    db: AsyncSession,
    *,
    actor: Optional[ActorContext] = None,
) -> CorrelateResponse:
    """Build correlation edges and NetworkX campaign clusters from extracted indicators."""
    complaints = list((await db.execute(select(Complaint).order_by(Complaint.id.asc()))).scalars().all())
    indicators = list((await db.execute(select(Indicator).order_by(Indicator.id.asc()))).scalars().all())
    known_map = {
        k.domain: k
        for k in (await db.execute(select(KnownDomain))).scalars().all()
    }
    domain_intel_rows = list((await db.execute(select(DomainIntel))).scalars().all())

    comp_by_id = {c.id: c for c in complaints}

    # Update domain indicator status_label from known_domains
    for ind in indicators:
        if ind.indicator_type == "domain":
            kd = known_map.get(normalize_domain_name(ind.normalized_value))
            ind.status_label = kd.status if kd else "New"

    # Group non-stoplisted indicators by (group, normalized_value) -> participating complaint IDs
    indicator_to_cids: dict[tuple[str, str], set[int]] = defaultdict(set)
    indicator_types_seen: dict[tuple[str, str], str] = {}
    for ind in indicators:
        norm = ind.normalized_value.strip().lower()
        if norm in CORRELATION_STOPLIST:
            continue
        group = INDICATOR_NODE_GROUP.get(ind.indicator_type)
        if not group:
            continue
        key = (group, norm)
        indicator_to_cids[key].add(ind.complaint_id)
        indicator_types_seen[key] = ind.indicator_type

    lookalikes = await compute_lookalikes(db)
    # Build edges in NetworkX for clustering (between complaints and shared indicators / lookalike domains)
    nx_graph = nx.Graph()
    for comp in complaints:
        nx_graph.add_node(f"cmp:{comp.id}", node_type="complaint", complaint_id=comp.id)

    pending_edges: list[dict[str, Any]] = []

    # 1. Shared indicator edges (>= 2 complaints)
    for (group, norm), cids in sorted(indicator_to_cids.items()):
        if len(cids) < 2:
            continue
        ind_node_id = f"{group}:{norm}"
        weight = INDICATOR_EDGE_WEIGHT.get(group, 0.5)
        districts = sorted({comp_by_id[cid].district for cid in cids if cid in comp_by_id})
        comp_refs = sorted({comp_by_id[cid].complaint_ref for cid in cids if cid in comp_by_id})
        nx_graph.add_node(ind_node_id, node_type=group, label=norm)
        for cid in sorted(cids):
            c_node_id = f"cmp:{cid}"
            nx_graph.add_edge(c_node_id, ind_node_id, weight=weight)
            pending_edges.append(
                {
                    "source_node_id": c_node_id,
                    "target_node_id": ind_node_id,
                    "edge_type": f"shared_{group}",
                    "reason": (
                        f"Shared {group.replace('_', ' ')} '{norm}' reported across "
                        f"{len(cids)} complaints in {len(districts)} district(s)."
                    ),
                    "evidence": {
                        "indicator_type": indicator_types_seen[(group, norm)],
                        "value": norm,
                        "complaint_refs": comp_refs[:15],
                        "complaint_count": len(cids),
                        "districts": districts,
                    },
                    "weight": weight,
                    "confidence": min(0.98, round(0.75 + 0.04 * min(len(cids), 5), 3)),
                    "complaint_ids_in_edge": [cid],
                }
            )

    # 2. Domain IP edges from DomainIntel (if available and shared across >=2 domains)
    ip_to_domains: dict[str, set[str]] = defaultdict(set)
    for di in domain_intel_rows:
        if di.ip_address:
            ip_to_domains[di.ip_address].add(normalize_domain_name(di.domain))
    for ip_addr, doms in ip_to_domains.items():
        if len(doms) >= 2:
            ip_node = f"ip:{ip_addr}"
            nx_graph.add_node(ip_node, node_type="ip", label=ip_addr)
            for dom in sorted(doms):
                if ("domain", dom) in indicator_to_cids:
                    dom_node = f"domain:{dom}"
                    nx_graph.add_node(dom_node, node_type="domain", label=dom)
                    nx_graph.add_edge(dom_node, ip_node, weight=0.75)
                    pending_edges.append(
                        {
                            "source_node_id": dom_node,
                            "target_node_id": ip_node,
                            "edge_type": "shared_ip",
                            "reason": f"Domains ({', '.join(sorted(doms))}) resolve to shared hosting IP {ip_addr}.",
                            "evidence": {"ip": ip_addr, "domains": sorted(doms)},
                            "weight": 0.75,
                            "confidence": 0.84,
                            "complaint_ids_in_edge": sorted(indicator_to_cids[("domain", dom)]),
                        }
                    )

    # 3. Look-alike domain edges (connect extracted domains to each other or to known domains)
    for lk in lookalikes:
        src_node = f"domain:{lk.suspect_domain}"
        # Only connect two extracted/known scam domains in the clustering graph if target is also extracted or known non-benign
        if lk.target_source == "known_domain":
            tgt_node = f"domain:{lk.target_domain}"
            w = round(0.85 * lk.similarity_score, 3)
            nx_graph.add_node(src_node, node_type="domain", label=lk.suspect_domain)
            nx_graph.add_node(tgt_node, node_type="domain", label=lk.target_domain)
            # Ensure suspect complaints connect to suspect domain node in graph if suspect was only in 1 complaint
            cids_for_suspect = indicator_to_cids.get(("domain", lk.suspect_domain), set())
            for cid in sorted(cids_for_suspect):
                c_node = f"cmp:{cid}"
                if not nx_graph.has_edge(c_node, src_node):
                    nx_graph.add_edge(c_node, src_node, weight=0.85)
                    pending_edges.append(
                        {
                            "source_node_id": c_node,
                            "target_node_id": src_node,
                            "edge_type": "shared_domain",
                            "reason": f"Complaint references look-alike domain '{lk.suspect_domain}'.",
                            "evidence": {"value": lk.suspect_domain, "complaint_refs": [comp_by_id[cid].complaint_ref]},
                            "weight": 0.85,
                            "confidence": 0.88,
                            "complaint_ids_in_edge": [cid],
                        }
                    )
            nx_graph.add_edge(src_node, tgt_node, weight=w)
            pending_edges.append(
                {
                    "source_node_id": src_node,
                    "target_node_id": tgt_node,
                    "edge_type": "lookalike_domain",
                    "reason": lk.reason,
                    "evidence": {
                        "suspect_domain": lk.suspect_domain,
                        "target_domain": lk.target_domain,
                        "techniques": lk.techniques,
                        "similarity_score": lk.similarity_score,
                    },
                    "weight": w,
                    "confidence": lk.similarity_score,
                    "complaint_ids_in_edge": sorted(
                        cids_for_suspect | indicator_to_cids.get(("domain", lk.target_domain), set())
                    ),
                }
            )

    # Clear existing complaint campaigns and non-infrastructure edges before persisting fresh cluster state
    infra_types = {
        "shared_ip",
        "shared_nameserver",
        "shared_ssl_cert",
        "shared_registrar_pattern",
        "redirect_or_page_link",
    }
    await db.execute(delete(CorrelationEdge).where(~CorrelationEdge.edge_type.in_(infra_types)))
    await db.execute(delete(Campaign).where(Campaign.cluster_kind == "complaint_campaign"))
    await db.flush()

    # Connected components containing >= 2 complaints -> Campaigns
    raw_components = [
        comp for comp in nx.connected_components(nx_graph)
        if sum(1 for n in comp if n.startswith("cmp:")) >= 2
    ]
    raw_components.sort(
        key=lambda nodes: -sum(1 for n in nodes if n.startswith("cmp:"))
    )

    node_to_campaign_id: dict[str, int] = {}
    created_campaigns: list[CampaignOut] = []

    for idx, comp_nodes in enumerate(raw_components, start=1):
        cids = sorted(int(n.split(":")[1]) for n in comp_nodes if n.startswith("cmp:"))
        districts = sorted({comp_by_id[cid].district for cid in cids if cid in comp_by_id})
        refs = [comp_by_id[cid].complaint_ref for cid in cids if cid in comp_by_id]

        shared_ind_list: list[CampaignSharedIndicator] = []
        total_ind_count = 0
        for n in sorted(comp_nodes):
            if n.startswith("cmp:"):
                continue
            grp, val = n.split(":", 1)
            linked_cids = indicator_to_cids.get((grp, val), set()) & set(cids)
            if linked_cids:
                total_ind_count += 1
                shared_ind_list.append(
                    CampaignSharedIndicator(
                        indicator_type=grp,
                        normalized_value=val,
                        complaint_count=len(linked_cids),
                        districts=sorted(
                            {comp_by_id[cid].district for cid in linked_cids if cid in comp_by_id}
                        ),
                    )
                )
        shared_ind_list.sort(key=lambda s: (-s.complaint_count, s.indicator_type, s.normalized_value))

        # Cluster score based on edge weights inside component
        subg = nx_graph.subgraph(comp_nodes)
        edge_weight_sum = sum(d.get("weight", 0.5) for _, _, d in subg.edges(data=True))
        top_drivers = [
            f"{s.indicator_type} '{s.normalized_value}' ({s.complaint_count} complaints)"
            for s in shared_ind_list[:3]
        ]
        summary = (
            f"Clustered {len(cids)} complaints across {len(districts)} TN district(s) via "
            + (", ".join(top_drivers) if top_drivers else "shared infrastructure")
            + "."
        )

        camp = Campaign(
            name=f"CAMP-{idx:02d}",
            cluster_kind="complaint_campaign",
            summary=summary,
            cluster_score=round(edge_weight_sum, 2),
            indicator_count=total_ind_count,
            complaint_count=len(cids),
            districts=districts,
            member_complaint_ids=cids,
            shared_indicators=[s.model_dump() for s in shared_ind_list],
            shared_attributes={"member_complaint_refs": refs},
        )
        db.add(camp)
        await db.flush()

        for n in comp_nodes:
            node_to_campaign_id[n] = camp.id

        created_campaigns.append(
            CampaignOut(
                id=camp.id,
                name=camp.name,
                summary=camp.summary,
                cluster_score=camp.cluster_score,
                indicator_count=camp.indicator_count,
                complaint_count=camp.complaint_count,
                districts=districts,
                member_complaint_ids=cids,
                member_complaint_refs=refs,
                shared_indicators=shared_ind_list,
                created_at=camp.created_at,
            )
        )

    for edge in pending_edges:
        cid_camp = node_to_campaign_id.get(edge["source_node_id"]) or node_to_campaign_id.get(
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
                campaign_id=cid_camp,
            )
        )

    if actor:
        await record_audit(
            db,
            actor=actor.name,
            actor_role=actor.role,
            action="correlate_intelligence",
            entity_type="campaign_clustering",
            entity_id="all",
            details={
                "edge_count": len(pending_edges),
                "campaign_count": len(created_campaigns),
                "lookalike_count": len(lookalikes),
            },
        )
    await db.commit()

    return CorrelateResponse(
        status="completed",
        edge_count=len(pending_edges),
        campaign_count=len(created_campaigns),
        lookalike_count=len(lookalikes),
        campaigns=created_campaigns,
    )


async def get_graph_view(
    db: AsyncSession,
    *,
    campaign_id: Optional[int] = None,
    node_type: Optional[str] = None,
    relation_type: Optional[str] = None,
    min_weight: float = 0.0,
    district: Optional[str] = None,
) -> GraphResponse:
    """Return Cytoscape-ready correlation nodes and edges with optional filters."""
    edges = list((await db.execute(select(CorrelationEdge))).scalars().all())
    # Auto-build correlations on first access if indicators exist but edges haven't been built yet
    if not edges:
        has_inds = (await db.execute(select(Indicator.id).limit(1))).scalar_one_or_none()
        if has_inds is not None:
            await rebuild_correlations(db)
            edges = list((await db.execute(select(CorrelationEdge))).scalars().all())

    complaints = {
        c.id: c for c in (await db.execute(select(Complaint))).scalars().all()
    }
    known_map = {
        k.domain: k.status for k in (await db.execute(select(KnownDomain))).scalars().all()
    }

    allowed_rels = (
        {r.strip() for r in relation_type.split(",") if r.strip()}
        if relation_type
        else None
    )

    filtered_edges = [
        e for e in edges
        if e.weight >= min_weight
        and (campaign_id is None or e.campaign_id == campaign_id)
        and (allowed_rels is None or e.edge_type in allowed_rels)
    ]

    if district:
        # Keep edges touching a complaint in that district (or secondary edges whose campaign/evidence involves it)
        district_comp_nodes = {
            f"cmp:{c.id}" for c in complaints.values() if c.district == district
        }
        connected_indicators = {
            e.target_node_id
            for e in filtered_edges
            if e.source_node_id in district_comp_nodes
        }
        filtered_edges = [
            e
            for e in filtered_edges
            if e.source_node_id in district_comp_nodes
            or e.target_node_id in connected_indicators
            or e.source_node_id in connected_indicators
        ]

    # Collect nodes from filtered edges
    node_ids: set[str] = set()
    for e in filtered_edges:
        node_ids.add(e.source_node_id)
        node_ids.add(e.target_node_id)

    nodes_map: dict[str, GraphNode] = {}
    for nid in sorted(node_ids):
        ntype, val = nid.split(":", 1)
        if ntype == "cmp":
            comp = complaints.get(int(val))
            if not comp:
                continue
            nodes_map[nid] = GraphNode(
                id=nid,
                node_type="complaint",
                label=comp.complaint_ref,
                status=comp.status,
                district=comp.district,
                complaint_id=comp.id,
                complaint_count=1,
                metadata={
                    "category": comp.category_reported,
                    "amount_lost": comp.amount_lost,
                    "incident_date": comp.incident_date,
                },
            )
        else:
            status_val = known_map.get(val, "New") if ntype == "domain" else None
            # Find complaint count from edges
            linked_cids = {
                e.source_node_id
                for e in filtered_edges
                if e.target_node_id == nid and e.source_node_id.startswith("cmp:")
            }
            nodes_map[nid] = GraphNode(
                id=nid,
                node_type=ntype,
                label=val,
                status=status_val,
                complaint_count=len(linked_cids),
                metadata={"group": ntype},
            )

    if node_type:
        allowed_types = {t.strip() for t in node_type.split(",") if t.strip()}
        keep_ids = {
            nid for nid, n in nodes_map.items() if n.node_type in allowed_types
        }
        nodes_map = {nid: n for nid, n in nodes_map.items() if nid in keep_ids}
        filtered_edges = [
            e
            for e in filtered_edges
            if e.source_node_id in keep_ids and e.target_node_id in keep_ids
        ]

    # Assign campaign_id on nodes based on incident edges
    for e in filtered_edges:
        if e.campaign_id:
            if e.source_node_id in nodes_map and nodes_map[e.source_node_id].campaign_id is None:
                nodes_map[e.source_node_id].campaign_id = e.campaign_id
            if e.target_node_id in nodes_map and nodes_map[e.target_node_id].campaign_id is None:
                nodes_map[e.target_node_id].campaign_id = e.campaign_id

    out_edges = [
        GraphEdge(
            id=f"edge-{e.id}",
            source=e.source_node_id,
            target=e.target_node_id,
            relation_type=e.edge_type,
            weight=e.weight,
            confidence=e.confidence,
            reason=e.reason,
            evidence=e.evidence or {},
            campaign_id=e.campaign_id,
        )
        for e in filtered_edges
    ]

    return GraphResponse(
        nodes=list(nodes_map.values()),
        edges=out_edges,
        total_nodes=len(nodes_map),
        total_edges=len(out_edges),
    )


async def get_related_complaints(
    db: AsyncSession, complaint_id: int
) -> RelatedComplaintsResponse:
    """Return complaints correlated with complaint_id via shared indicators or campaigns."""
    comp = (
        await db.execute(select(Complaint).where(Complaint.id == complaint_id))
    ).scalar_one_or_none()
    if not comp:
        raise ValueError("Complaint not found")

    edges = list((await db.execute(select(CorrelationEdge))).scalars().all())
    if not edges:
        has_inds = (await db.execute(select(Indicator.id).limit(1))).scalar_one_or_none()
        if has_inds is not None:
            await rebuild_correlations(db)
            edges = list((await db.execute(select(CorrelationEdge))).scalars().all())

    my_node = f"cmp:{complaint_id}"
    my_edges = [e for e in edges if e.source_node_id == my_node]
    my_indicator_nodes = {e.target_node_id for e in my_edges}
    my_campaign_id = next((e.campaign_id for e in my_edges if e.campaign_id), None)

    camp_obj = None
    if my_campaign_id:
        camp_obj = (
            await db.execute(select(Campaign).where(Campaign.id == my_campaign_id))
        ).scalar_one_or_none()

    # Map other complaints sharing any indicator node with this complaint (or in same campaign)
    related_reasons: dict[int, list[str]] = defaultdict(list)
    related_values: dict[int, set[str]] = defaultdict(set)
    related_conf: dict[int, float] = defaultdict(float)

    for e in edges:
        if e.target_node_id in my_indicator_nodes and e.source_node_id.startswith("cmp:"):
            other_id = int(e.source_node_id.split(":")[1])
            if other_id == complaint_id:
                continue
            val = e.target_node_id.split(":", 1)[1]
            related_reasons[other_id].append(f"Shared {e.edge_type.replace('shared_', '')}: {val}")
            related_values[other_id].add(val)
            related_conf[other_id] = max(related_conf[other_id], e.confidence)

    if camp_obj and camp_obj.member_complaint_ids:
        for other_id in camp_obj.member_complaint_ids:
            if other_id != complaint_id and other_id not in related_reasons:
                related_reasons[other_id].append(
                    f"Same campaign cluster ({camp_obj.name}) via multi-hop shared infrastructure"
                )
                related_conf[other_id] = max(related_conf[other_id], 0.78)

    if not related_reasons:
        return RelatedComplaintsResponse(
            complaint_id=comp.id,
            complaint_ref=comp.complaint_ref,
            campaign_id=camp_obj.id if camp_obj else None,
            campaign_name=camp_obj.name if camp_obj else None,
            related=[],
        )

    other_comps = (
        await db.execute(
            select(Complaint).where(Complaint.id.in_(list(related_reasons.keys())))
        )
    ).scalars().all()

    items = [
        RelatedComplaintItem(
            complaint_id=oc.id,
            complaint_ref=oc.complaint_ref,
            district=oc.district,
            category_reported=oc.category_reported,
            status=oc.status,
            relation_reasons=sorted(set(related_reasons[oc.id])),
            shared_values=sorted(related_values[oc.id]),
            confidence=round(related_conf[oc.id], 3),
            campaign_id=camp_obj.id if camp_obj else None,
            campaign_name=camp_obj.name if camp_obj else None,
        )
        for oc in other_comps
    ]
    items.sort(key=lambda x: (-len(x.shared_values), -x.confidence, x.complaint_ref))

    return RelatedComplaintsResponse(
        complaint_id=comp.id,
        complaint_ref=comp.complaint_ref,
        campaign_id=camp_obj.id if camp_obj else None,
        campaign_name=camp_obj.name if camp_obj else None,
        related=items,
    )
