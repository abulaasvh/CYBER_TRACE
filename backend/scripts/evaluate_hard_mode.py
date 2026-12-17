"""Evaluate clustering engine honestly on both Easy Mode and Hard Mode datasets.

Note: Does NOT tune the engine. Writes exact findings for docs/limitations.md.
Usage:
    python -m scripts.evaluate_hard_mode
"""

import asyncio
import json
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.actor import ActorContext
from app.models import Base
from app.models.complaint import Complaint
from app.models.intelligence import KnownDomain
from app.services.correlation import rebuild_correlations
from app.services.extraction import analyze_complaints
from scripts.evaluate_clustering import evaluate_clusters_against_truth
from scripts.seed import (
    export_hard_mode_files,
    generate_hard_mode_complaints_with_truth,
    generate_known_domains,
    generate_synthetic_complaints_with_truth,
)


async def _eval_dataset(records: list[dict], ground_truth: dict[str, str], include_known_domains: bool) -> dict:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with session_maker() as db:
        if include_known_domains:
            for kd in generate_known_domains():
                db.add(KnownDomain(**kd))
        for rec in records:
            db.add(
                Complaint(
                    complaint_ref=rec["complaint_ref"],
                    district=rec["district"],
                    category_reported=rec["category_reported"],
                    sub_category=rec.get("sub_category"),
                    crime_additional_info=rec["crime_additional_info"],
                    complainant_alias=rec.get("complainant_alias"),
                    amount_lost=rec.get("amount_lost"),
                    incident_date=rec.get("incident_date"),
                    status="New",
                    raw_row=rec,
                )
            )
        await db.commit()

        actor = ActorContext(name="Evaluator", role="analyst")
        await analyze_complaints(
            db, complaint_ids=[], analyze_all=True, use_llm=False, actor=actor
        )
        corr = await rebuild_correlations(db, actor=actor)
        discovered = [
            {"name": c.name, "member_complaint_refs": c.member_complaint_refs}
            for c in corr.campaigns
        ]

    await engine.dispose()
    return evaluate_clusters_against_truth(discovered, ground_truth)


async def main() -> None:
    data_dir = Path(__file__).resolve().parents[2] / "data"

    easy_records, easy_truth = generate_synthetic_complaints_with_truth()
    easy_metrics = await _eval_dataset(easy_records, easy_truth, include_known_domains=True)

    hard_records, hard_truth = generate_hard_mode_complaints_with_truth()
    export_hard_mode_files(hard_records, hard_truth, data_dir)
    hard_metrics = await _eval_dataset(hard_records, hard_truth, include_known_domains=False)

    print(
        json.dumps(
            {
                "easy_mode": easy_metrics,
                "hard_mode": hard_metrics,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
