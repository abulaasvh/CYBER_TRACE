"""Tests for Module 3: look-alike detection, stoplist, edge evidence, domain status, and ground-truth clustering."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.models.complaint import Complaint
from app.models.intelligence import KnownDomain
from app.services.correlation import (
    compare_domains_lookalike,
    lookup_domain_status,
    rebuild_correlations,
)
from app.services.extraction import analyze_complaints
from scripts.evaluate_clustering import evaluate_clusters_against_truth
from scripts.seed import (
    generate_known_domains,
    generate_synthetic_complaints_with_truth,
)


# 1. Look-alike positive cases
def test_lookalike_levenshtein_edit_distance() -> None:
    m = compare_domains_lookalike(
        "invest-examples.test",
        "invest-example.test",
        target_source="known_domain",
        brand_or_status="Blacklisted",
    )
    assert m is not None
    assert m.edit_distance == 1
    assert m.similarity_score >= 0.9
    assert "levenshtein_edit_distance" in m.techniques


@pytest.mark.parametrize(
    "suspect,target",
    [
        ("icic1-verify-secure.test", "icici-verify-secure.test"),  # 1/i homoglyph
        ("icicibank0.com", "icicibank.com"),  # edit / 0 suffix
        ("paypa1-login.test", "paypal-login.test"),  # 1/l homoglyph
        ("arnazon.in", "amazon.in"),  # rn -> m homoglyph
        ("ісісіbаnk.com", "icicibank.com"),  # Cyrillic confusable і, с, а
    ],
)
def test_lookalike_homoglyph_positive(suspect: str, target: str) -> None:
    m = compare_domains_lookalike(
        suspect, target, target_source="protected_brand", brand_or_status="Brand"
    )
    assert m is not None
    assert m.similarity_score >= 0.82


def test_lookalike_tld_swap_and_bait_word_insertion() -> None:
    tld_match = compare_domains_lookalike(
        "icicibank.xyz",
        "icicibank.com",
        target_source="protected_brand",
        brand_or_status="ICICI Bank",
    )
    assert tld_match is not None
    assert "tld_swap" in tld_match.techniques

    bait_match = compare_domains_lookalike(
        "icici-verify-secure.test",
        "icicibank.com",
        target_source="protected_brand",
        brand_or_status="ICICI Bank",
    )
    assert bait_match is not None
    assert "hyphen_word_insertion" in bait_match.techniques


# 2. Look-alike negative cases
@pytest.mark.parametrize(
    "suspect,target",
    [
        ("icicibank.com", "icicibank.com"),
        ("google.com", "icicibank.com"),
        ("chennai-weather-news.test", "hdfcbank.com"),
        ("promo105.test", "amazon.in"),
        ("parcel-track-102.test", "onlinesbi.sbi"),
    ],
)
def test_lookalike_negative_cases(suspect: str, target: str) -> None:
    m = compare_domains_lookalike(
        suspect, target, target_source="protected_brand", brand_or_status="Brand"
    )
    assert m is None


# 3. Stoplist & edge evidence/weight test
@pytest.mark.asyncio
async def test_stoplist_and_edge_evidence_weights(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    csv_data = (
        "Complaint ID,District,Category,Crime Additional Information\n"
        "TN-STOP-1,Chennai,Other,Contacted via https://gmail.com and https://whatsapp.com on +919840088888\n"
        "TN-STOP-2,Madurai,Other,Messaged https://gmail.com and https://whatsapp.com paid shared@upi\n"
        "TN-LINK-1,Salem,Fraud,Paid shared@upi via +919840088888 on https://evil-sim.test\n"
    ).encode("utf-8")
    await client.post("/complaints/upload", files={"file": ("stop.csv", csv_data, "text/csv")})
    await client.post("/analyze", json={"analyze_all": True, "use_llm": False})
    corr = await client.post("/correlate")
    assert corr.status_code == 200

    graph = (await client.get("/graph")).json()
    node_labels = {n["label"] for n in graph["nodes"]}
    # Stoplisted generic domains must never appear in graph
    assert "gmail.com" not in node_labels
    assert "whatsapp.com" not in node_labels

    # Shared payment ID & phone edges exist with evidence & payment weight > phone weight
    edges = graph["edges"]
    upi_edges = [e for e in edges if e["relation_type"] == "shared_payment_id"]
    phone_edges = [e for e in edges if e["relation_type"] == "shared_phone"]
    assert len(upi_edges) == 2
    assert len(phone_edges) == 2
    assert upi_edges[0]["weight"] > phone_edges[0]["weight"]
    assert upi_edges[0]["reason"]
    assert upi_edges[0]["evidence"]["complaint_count"] == 2
    assert upi_edges[0]["confidence"] > 0.7


# 4. Domain status lookup test
@pytest.mark.asyncio
async def test_domain_status_lookup_seeded_and_default_new(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add(
        KnownDomain(
            domain="invest-example.test",
            status="Blacklisted",
            source="TN Cyber Cell Watchlist",
            reported_date="2026-10-12",
            reason="Known fake investment portal.",
            reliability="high",
        )
    )
    await db_session.commit()

    known = await lookup_domain_status(db_session, "invest-example.test")
    assert known.status == "Blacklisted"
    assert known.reliability == "high"

    unknown_res = await client.get("/domains/unseen-domain-999.test/status")
    assert unknown_res.status_code == 200
    assert unknown_res.json()["status"] == "New"


# 5. Ground-truth cluster evaluation on full 200 synthetic dataset
@pytest.mark.asyncio
async def test_cluster_ground_truth_200_complaints(db_session: AsyncSession) -> None:
    records, ground_truth = generate_synthetic_complaints_with_truth()
    for kd in generate_known_domains():
        db_session.add(KnownDomain(**kd))
    for rec in records:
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
    await db_session.commit()

    actor = ActorContext(name="Test Evaluator", role="analyst")
    await analyze_complaints(
        db_session, complaint_ids=[], analyze_all=True, use_llm=False, actor=actor
    )
    corr = await rebuild_correlations(db_session, actor=actor)

    discovered = [
        {"name": c.name, "member_complaint_refs": c.member_complaint_refs}
        for c in corr.campaigns
    ]
    metrics = evaluate_clusters_against_truth(discovered, ground_truth)

    assert metrics["ground_truth_campaigns"] == 4
    assert metrics["discovered_campaigns"] == 4
    assert metrics["false_merges"] == []
    assert metrics["precision"] == 1.0
    assert metrics["recall"] == 1.0
