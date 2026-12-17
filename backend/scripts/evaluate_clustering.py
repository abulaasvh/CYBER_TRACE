"""Offline evaluation comparing discovered campaigns against data/ground_truth.json.

Note: The CYBERTRACE application never reads ground_truth.json.
"""

import asyncio
from collections import defaultdict
from itertools import combinations
import json
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.complaint import Complaint
from app.models.intelligence import Campaign


def evaluate_clusters_against_truth(
    discovered_campaigns: list[dict[str, Any]],
    ground_truth: dict[str, str],
) -> dict[str, Any]:
    """Compute pairwise precision, recall, F1, and false-merge analysis.

    Pairs of complaints sharing a non-'noise' ground-truth campaign are positive ground-truth pairs.
    Pairs placed in the same discovered campaign are predicted positive pairs.
    """
    true_groups: dict[str, list[str]] = defaultdict(list)
    for ref, label in ground_truth.items():
        if label != "noise":
            true_groups[label].append(ref)

    true_pairs: set[tuple[str, str]] = set()
    for refs in true_groups.values():
        for a, b in combinations(sorted(refs), 2):
            true_pairs.add((a, b))

    pred_pairs: set[tuple[str, str]] = set()
    false_merges: list[dict[str, Any]] = []
    campaign_breakdown: list[dict[str, Any]] = []

    for camp in discovered_campaigns:
        refs = sorted(camp.get("member_complaint_refs", []))
        for a, b in combinations(refs, 2):
            pred_pairs.add((a, b))

        label_counts: dict[str, int] = defaultdict(int)
        for ref in refs:
            label_counts[ground_truth.get(ref, "unknown")] += 1

        campaign_breakdown.append(
            {
                "campaign": camp.get("name"),
                "size": len(refs),
                "truth_distribution": dict(label_counts),
            }
        )
        non_noise_labels = [k for k in label_counts if k != "noise"]
        if len(non_noise_labels) > 1 or ("noise" in label_counts and non_noise_labels):
            false_merges.append(
                {
                    "campaign": camp.get("name"),
                    "mixed_labels": dict(label_counts),
                }
            )

    tp = len(true_pairs & pred_pairs)
    fp = len(pred_pairs - true_pairs)
    fn = len(true_pairs - pred_pairs)

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    return {
        "ground_truth_campaigns": len(true_groups),
        "discovered_campaigns": len(discovered_campaigns),
        "true_positive_pairs": tp,
        "false_positive_pairs": fp,
        "false_negative_pairs": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "false_merges": false_merges,
        "campaign_breakdown": campaign_breakdown,
    }


async def run_evaluation() -> dict[str, Any]:
    data_dir = settings.data_path
    if not (data_dir / "ground_truth.json").exists():
        data_dir = Path(__file__).resolve().parents[2] / "data"
    truth_path = data_dir / "ground_truth.json"
    ground_truth: dict[str, str] = json.loads(truth_path.read_text(encoding="utf-8"))

    async with AsyncSessionLocal() as db:
        campaigns = list(
            (
                await db.execute(
                    select(Campaign)
                    .where(Campaign.cluster_kind == "complaint_campaign")
                    .order_by(Campaign.id.asc())
                )
            )
            .scalars()
            .all()
        )
        infra_clusters = list(
            (
                await db.execute(
                    select(Campaign)
                    .where(Campaign.cluster_kind == "infrastructure_cluster")
                    .order_by(Campaign.id.asc())
                )
            )
            .scalars()
            .all()
        )
        comps = {c.id: c.complaint_ref for c in (await db.execute(select(Complaint))).scalars().all()}

    discovered = [
        {
            "name": c.name,
            "member_complaint_refs": [
                comps[cid] for cid in (c.member_complaint_ids or []) if cid in comps
            ],
        }
        for c in campaigns
    ]
    infra_discovered = [
        {
            "name": c.name,
            "member_complaint_refs": [
                comps[cid] for cid in (c.member_complaint_ids or []) if cid in comps
            ],
        }
        for c in infra_clusters
    ]
    report = evaluate_clusters_against_truth(discovered, ground_truth)
    if infra_discovered:
        report["infrastructure_evaluation"] = evaluate_clusters_against_truth(
            infra_discovered, ground_truth
        )
    return report


if __name__ == "__main__":
    result = asyncio.run(run_evaluation())
    print(json.dumps(result, indent=2))
