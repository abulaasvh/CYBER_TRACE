"""Generate 200 synthetic TN NCRP complaints across 8 districts, 40+ known domains, and ground_truth.json.

Usage:
    python -m scripts.seed
"""

import asyncio
from datetime import date, timedelta
import json
from pathlib import Path
import random
from typing import Any

import pandas as pd
from sqlalchemy import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.complaint import Complaint, UploadBatch
from app.models.intelligence import KnownDomain
from app.services.audit import record_audit

TN_DISTRICTS = [
    "Chennai",
    "Coimbatore",
    "Madurai",
    "Tiruchirappalli",
    "Salem",
    "Tirunelveli",
    "Erode",
    "Vellore",
]


def generate_known_domains() -> list[dict[str, Any]]:
    """Generate ~42 local threat intelligence domain records across all statuses."""
    return [
        # Campaign-linked synthetic domains (note: look-alikes invest-examples.test & icic1-verify-secure.test intentionally omitted so they default to New)
        {
            "domain": "invest-example.test",
            "status": "Blacklisted",
            "source": "TN Cyber Cell Watchlist",
            "reported_date": "2026-10-12",
            "reason": "Repeated fake high-yield stock trading portal collecting funds via personal UPI handles.",
            "reliability": "high",
        },
        {
            "domain": "apex-invest-tn.test",
            "status": "Previously Reported",
            "source": "NCRP District Feed (Chennai)",
            "reported_date": "2026-10-28",
            "reason": "Associated with TN Wealth VIP Telegram investment group.",
            "reliability": "high",
        },
        {
            "domain": "tn-govt-jobs-portal.test",
            "status": "Blacklisted",
            "source": "TN Cyber Cell Watchlist",
            "reported_date": "2026-10-15",
            "reason": "Impersonates Tamil Nadu government recruitment board and collects advance fees.",
            "reliability": "high",
        },
        {
            "domain": "tnjobs-apply.test",
            "status": "Under Monitoring",
            "source": "Cyber Patrol Crawler",
            "reported_date": "2026-11-04",
            "reason": "Collects registration charges via tnjobs.hr@okaxis.",
            "reliability": "medium",
        },
        {
            "domain": "icici-verify-secure.test",
            "status": "Blacklisted",
            "source": "Banking CERT Advisory (Sim)",
            "reported_date": "2026-10-19",
            "reason": "Look-alike banking KYC credential harvesting site mimicking icicibank.com.",
            "reliability": "high",
        },
        {
            "domain": "sbi-kyc-update.test",
            "status": "Previously Reported",
            "source": "NCRP District Feed (Coimbatore)",
            "reported_date": "2026-10-25",
            "reason": "Reported in multiple PAN/KYC SMS phishing complaints.",
            "reliability": "high",
        },
        {
            "domain": "chennai-megadeals.test",
            "status": "Previously Reported",
            "source": "NCRP District Feed (Chennai)",
            "reported_date": "2026-11-01",
            "reason": "Fake festival electronics storefront collecting UPI payments without delivery.",
            "reliability": "high",
        },
        {
            "domain": "madurai-megadeals.test",
            "status": "Under Monitoring",
            "source": "Social Patrol Lead",
            "reported_date": "2026-11-06",
            "reason": "Shares payment handle megadeals.pay@ybl with chennai-megadeals.test.",
            "reliability": "medium",
        },
        # Benign / Whitelisted real brands & common platforms
        {
            "domain": "icicibank.com",
            "status": "Whitelisted/Benign",
            "source": "Protected Brand Registry",
            "reported_date": "2026-01-01",
            "reason": "Official ICICI Bank domain.",
            "reliability": "high",
        },
        {
            "domain": "onlinesbi.sbi",
            "status": "Whitelisted/Benign",
            "source": "Protected Brand Registry",
            "reported_date": "2026-01-01",
            "reason": "Official State Bank of India netbanking portal.",
            "reliability": "high",
        },
        {
            "domain": "sbi.co.in",
            "status": "Whitelisted/Benign",
            "source": "Protected Brand Registry",
            "reported_date": "2026-01-01",
            "reason": "Official State Bank of India corporate domain.",
            "reliability": "high",
        },
        {
            "domain": "hdfcbank.com",
            "status": "Whitelisted/Benign",
            "source": "Protected Brand Registry",
            "reported_date": "2026-01-01",
            "reason": "Official HDFC Bank domain.",
            "reliability": "high",
        },
        {
            "domain": "axisbank.com",
            "status": "Whitelisted/Benign",
            "source": "Protected Brand Registry",
            "reported_date": "2026-01-01",
            "reason": "Official Axis Bank domain.",
            "reliability": "high",
        },
        {
            "domain": "indianbank.in",
            "status": "Whitelisted/Benign",
            "source": "Protected Brand Registry",
            "reported_date": "2026-01-01",
            "reason": "Official Indian Bank domain.",
            "reliability": "high",
        },
        {
            "domain": "tn.gov.in",
            "status": "Whitelisted/Benign",
            "source": "Government Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Official Government of Tamil Nadu portal.",
            "reliability": "high",
        },
        {
            "domain": "tnusrb.tn.gov.in",
            "status": "Whitelisted/Benign",
            "source": "Government Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Official Tamil Nadu Uniformed Services Recruitment Board.",
            "reliability": "high",
        },
        {
            "domain": "tnpsc.gov.in",
            "status": "Whitelisted/Benign",
            "source": "Government Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Official Tamil Nadu Public Service Commission.",
            "reliability": "high",
        },
        {
            "domain": "npci.org.in",
            "status": "Whitelisted/Benign",
            "source": "Payments Infrastructure Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Official National Payments Corporation of India.",
            "reliability": "high",
        },
        {
            "domain": "paytm.com",
            "status": "Whitelisted/Benign",
            "source": "Payments Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Official Paytm domain.",
            "reliability": "high",
        },
        {
            "domain": "phonepe.com",
            "status": "Whitelisted/Benign",
            "source": "Payments Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Official PhonePe domain.",
            "reliability": "high",
        },
        {
            "domain": "amazon.in",
            "status": "Whitelisted/Benign",
            "source": "E-Commerce Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Official Amazon India storefront.",
            "reliability": "high",
        },
        {
            "domain": "flipkart.com",
            "status": "Whitelisted/Benign",
            "source": "E-Commerce Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Official Flipkart storefront.",
            "reliability": "high",
        },
        {
            "domain": "google.com",
            "status": "Whitelisted/Benign",
            "source": "Common Infrastructure Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Common search & infrastructure domain.",
            "reliability": "high",
        },
        {
            "domain": "gmail.com",
            "status": "Whitelisted/Benign",
            "source": "Common Infrastructure Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Common webmail provider.",
            "reliability": "high",
        },
        {
            "domain": "whatsapp.com",
            "status": "Whitelisted/Benign",
            "source": "Common Platform Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Official messaging platform domain.",
            "reliability": "high",
        },
        {
            "domain": "instagram.com",
            "status": "Whitelisted/Benign",
            "source": "Common Platform Allowlist",
            "reported_date": "2026-01-01",
            "reason": "Official social platform domain.",
            "reliability": "high",
        },
        # Unrelated synthetic patrol intelligence records (16 records -> 42 total)
        {
            "domain": "instant-rupee-loan.test",
            "status": "Previously Actioned",
            "source": "TN Cyber Cell Notice Log",
            "reported_date": "2026-09-10",
            "reason": "Illegal digital lending APK portal; Section 79(3)(b) notice issued.",
            "reliability": "high",
        },
        {
            "domain": "fast-courier-customs.test",
            "status": "Blacklisted",
            "source": "Parcel Scam Feed",
            "reported_date": "2026-10-03",
            "reason": "Fake customs clearance fee payment portal.",
            "reliability": "high",
        },
        {
            "domain": "tn-eb-bill-pay-now.test",
            "status": "Under Monitoring",
            "source": "TANGEDCO Alert (Sim)",
            "reported_date": "2026-11-10",
            "reason": "Suspicious electricity disconnection SMS landing page.",
            "reliability": "medium",
        },
        {
            "domain": "verify-human-gate.test",
            "status": "Under Monitoring",
            "source": "Cyber Patrol Queue",
            "reported_date": "2026-11-12",
            "reason": "Suspected subsidy phishing link gated by anti-bot challenge.",
            "reliability": "low",
        },
        {
            "domain": "timeout-gateway.test",
            "status": "Previously Reported",
            "source": "NCRP Madurai Feed",
            "reported_date": "2026-11-14",
            "reason": "Reported loan scam endpoint currently unresponsive.",
            "reliability": "medium",
        },
        {
            "domain": "gold-trade-chennai.test",
            "status": "Previously Actioned",
            "source": "TN Cyber Cell Notice Log",
            "reported_date": "2026-08-22",
            "reason": "Suspended fraudulent bullion investment domain.",
            "reliability": "high",
        },
        {
            "domain": "hdfc-pan-refresh.test",
            "status": "Blacklisted",
            "source": "Banking CERT Advisory (Sim)",
            "reported_date": "2026-10-08",
            "reason": "Impersonates HDFC Bank PAN update page.",
            "reliability": "high",
        },
        {
            "domain": "axis-reward-claim.test",
            "status": "Previously Reported",
            "source": "Banking CERT Advisory (Sim)",
            "reported_date": "2026-10-11",
            "reason": "Credit card reward point phishing template.",
            "reliability": "medium",
        },
        {
            "domain": "tamil-matrimony-vip-pay.test",
            "status": "Under Monitoring",
            "source": "Cyber Patrol Crawler",
            "reported_date": "2026-11-02",
            "reason": "Suspicious romance/matrimony verification fee page.",
            "reliability": "low",
        },
        {
            "domain": "crypto-doubler-ind.test",
            "status": "Blacklisted",
            "source": "OSINT Feed (Sim)",
            "reported_date": "2026-09-29",
            "reason": "Collects USDT TRC-20 deposits promising guaranteed returns.",
            "reliability": "high",
        },
        {
            "domain": "tn-ration-card-update.test",
            "status": "Previously Reported",
            "source": "NCRP Salem Feed",
            "reported_date": "2026-10-30",
            "reason": "Misleading government ration card e-KYC link.",
            "reliability": "medium",
        },
        {
            "domain": "airport-dutyfree-deals.test",
            "status": "Previously Actioned",
            "source": "TN Cyber Cell Notice Log",
            "reported_date": "2026-09-02",
            "reason": "Takedown completed for fake duty-free storefront.",
            "reliability": "high",
        },
        {
            "domain": "parttime-youtube-like.test",
            "status": "Blacklisted",
            "source": "Task Scam Feed (Sim)",
            "reported_date": "2026-10-21",
            "reason": "Prepaid Telegram task scam onboarding site.",
            "reliability": "high",
        },
        {
            "domain": "paytm-kyc-express.test",
            "status": "Previously Reported",
            "source": "Payments Fraud Feed (Sim)",
            "reported_date": "2026-10-17",
            "reason": "Wallet KYC phishing form.",
            "reliability": "high",
        },
        {
            "domain": "amazon-lucky-spin-tn.test",
            "status": "Under Monitoring",
            "source": "Cyber Patrol Crawler",
            "reported_date": "2026-11-08",
            "reason": "Suspicious promotional spin-wheel site.",
            "reliability": "medium",
        },
        {
            "domain": "local-civic-helpdesk.test",
            "status": "New",
            "source": "Analyst Intake",
            "reported_date": "2026-11-19",
            "reason": "Pending verification from district patrol intake.",
            "reliability": "low",
        },
    ]


def generate_synthetic_complaints_with_truth(
    seed: int = 2026,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Build 200 deterministic synthetic complaints and separate ground-truth campaign labels."""
    rng = random.Random(seed)
    base_date = date(2026, 10, 1)
    records: list[dict[str, Any]] = []
    ground_truth: dict[str, str] = {}

    # 1. Fixed end-to-end demo scenario TN-2026-001 (Campaign 1)
    records.append(
        {
            "complaint_ref": "TN-2026-001",
            "district": "Chennai",
            "category_reported": "Online Financial Fraud",
            "sub_category": "Fake Investment / Trading",
            "crime_additional_info": (
                "Saw Telegram channel t.me/tn_wealth_vip promising 3x weekly stock profit on "
                "https://invest-example.test. Transferred Rs. 45000 to UPI sample@upi after speaking "
                "with +919840011001. லாபம் கிடைக்கும் என்று நம்பி பணம் அனுப்பினேன்; now account blocked."
            ),
            "complainant_alias": "Synth_Citizen_001",
            "amount_lost": 45000.0,
            "incident_date": "2026-11-18",
        }
    )
    ground_truth["TN-2026-001"] = "campaign_1_fake_investment"

    counter = 2

    def next_ref() -> str:
        nonlocal counter
        ref = f"TN-2026-{counter:03d}"
        counter += 1
        return ref

    def rand_date() -> str:
        return (base_date + timedelta(days=rng.randint(0, 65))).isoformat()

    # Campaign 1: 34 additional Fake Investment complaints (total 35 with TN-2026-001)
    inv_domains = ["invest-example.test", "invest-examples.test", "apex-invest-tn.test"]
    inv_upis = ["sample@upi", "apex.wealth@upi"]
    inv_templates = [
        "Joined {tg} and registered on https://{dom}. Paid Rs.{amt} via UPI {upi}. Adhil weekly double profit varum nu sonnanga.",
        "Received WhatsApp link wa.me/919840011001 promoting https://{dom} trading app. Sent Rs.{amt} to {upi}. பணம் திரும்ப கிடைக்கவில்லை.",
        "Facebook ad led to https://{dom} VIP stock group. Contact email support@{dom} asked Rs.{amt} deposit to {upi}.",
    ]
    for i in range(34):
        dom = inv_domains[i % len(inv_domains)]
        upi = inv_upis[i % len(inv_upis)]
        amt = rng.choice([12000, 25000, 45000, 75000, 110000])
        ref = next_ref()
        narrative = inv_templates[(i + i // 3) % len(inv_templates)].format(
            dom=dom, upi=upi, amt=amt, tg="t.me/tn_wealth_vip"
        )
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[i % len(TN_DISTRICTS)],
                "category_reported": "Online Financial Fraud",
                "sub_category": "Fake Investment / Trading",
                "crime_additional_info": narrative,
                "complainant_alias": f"Synth_Citizen_{counter - 1:03d}",
                "amount_lost": float(amt),
                "incident_date": rand_date(),
            }
        )
        ground_truth[ref] = "campaign_1_fake_investment"

    # Campaign 2: 30 Fake Job / Task complaints
    job_domains = ["tn-govt-jobs-portal.test", "tnjobs-apply.test"]
    job_templates = [
        "Applied for data entry job on https://{dom}. HR called from +919840022002 and collected Rs.{amt} fee to tnjobs.hr@okaxis. வேலை கிடைக்கும் என ஏமாற்றினார்கள்.",
        "WhatsApp message wa.me/919840022002 offered TN Skill mission job via https://{dom}. Paid registration charge Rs.{amt} to tnjobs.hr@okaxis and emailed hr@tn-govt-jobs-portal.test.",
        "Job offer letter kettu https://{dom} portal-la details enter pannen. Rs.{amt} processing fee paid via tnjobs.hr@okaxis.",
    ]
    for i in range(30):
        dom = job_domains[i % len(job_domains)]
        amt = rng.choice([1500, 3500, 5000, 8500])
        ref = next_ref()
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[(i + 2) % len(TN_DISTRICTS)],
                "category_reported": "Online Job Fraud",
                "sub_category": "Fake Recruitment Portal",
                "crime_additional_info": job_templates[(i + i // 2) % len(job_templates)].format(
                    dom=dom, amt=amt
                ),
                "complainant_alias": f"Synth_Citizen_{counter - 1:03d}",
                "amount_lost": float(amt),
                "incident_date": rand_date(),
            }
        )
        ground_truth[ref] = "campaign_2_fake_job"

    # Campaign 3: 30 Look-alike Bank / KYC Phishing complaints
    bank_domains = ["icici-verify-secure.test", "icic1-verify-secure.test", "sbi-kyc-update.test"]
    bank_templates = [
        "SMS warned account will freeze today. Opened https://{dom} and submitted netbanking login + OTP from +919840033003. Lost Rs.{amt}. வங்கி கணக்கு முடக்கப்படும் என பயமுறுத்தினர்.",
        "Caller +919840033003 told me to update PAN KYC at https://{dom}. Immediately Rs.{amt} debited after entering password.",
        "Email from alerts@icici-verify-secure.test asked to verify KYC link https://{dom}. Lost Rs.{amt} from savings account.",
    ]
    for i in range(30):
        dom = bank_domains[i % len(bank_domains)]
        amt = rng.choice([18000, 32000, 54000, 95000])
        ref = next_ref()
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[(i + 4) % len(TN_DISTRICTS)],
                "category_reported": "Online Banking / Phishing",
                "sub_category": "KYC Update Phishing",
                "crime_additional_info": bank_templates[(i + i // 3) % len(bank_templates)].format(
                    dom=dom, amt=amt
                ),
                "complainant_alias": f"Synth_Citizen_{counter - 1:03d}",
                "amount_lost": float(amt),
                "incident_date": rand_date(),
            }
        )
        ground_truth[ref] = "campaign_3_bank_phishing"

    # Campaign 4: 25 Fake E-Commerce Shop complaints
    shop_domains = ["chennai-megadeals.test", "madurai-megadeals.test"]
    shop_templates = [
        "Instagram page @chennai_megadeals_official advertised 80% festival offer on https://{dom}. Paid Rs.{amt} to megadeals.pay@ybl. Order vandhadhe illai.",
        "Bought electronics on https://{dom} via wa.me/919840011223. Paid Rs.{amt} to UPI megadeals.pay@ybl. பொருள் அனுப்பவில்லை, எண் switch off.",
    ]
    for i in range(25):
        dom = shop_domains[i % len(shop_domains)]
        amt = rng.choice([1999, 3499, 6999, 12500])
        ref = next_ref()
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[(i + 1) % len(TN_DISTRICTS)],
                "category_reported": "E-Commerce Fraud",
                "sub_category": "Fake Online Store",
                "crime_additional_info": shop_templates[(i + i // 2) % len(shop_templates)].format(
                    dom=dom, amt=amt
                ),
                "complainant_alias": f"Synth_Citizen_{counter - 1:03d}",
                "amount_lost": float(amt),
                "incident_date": rand_date(),
            }
        )
        ground_truth[ref] = "campaign_4_fake_ecommerce"

    # Edge-case mock scanner complaints (CAPTCHA & Timeout) + 78 single-off noise complaints = 80
    ref_captcha = next_ref()
    records.append(
        {
            "complaint_ref": ref_captcha,
            "district": "Coimbatore",
            "category_reported": "Online Financial Fraud",
            "sub_category": "Suspicious Link",
            "crime_additional_info": (
                "Received link https://verify-human-gate.test claiming subsidy claim. "
                "Site blocked behind human verification check; contacted +919840055001."
            ),
            "complainant_alias": f"Synth_Citizen_{counter - 1:03d}",
            "amount_lost": 0.0,
            "incident_date": rand_date(),
        }
    )
    ground_truth[ref_captcha] = "noise"

    ref_timeout = next_ref()
    records.append(
        {
            "complaint_ref": ref_timeout,
            "district": "Madurai",
            "category_reported": "Online Financial Fraud",
            "sub_category": "Unreachable Portal",
            "crime_additional_info": (
                "Fraudster shared https://timeout-gateway.test via Facebook fb.com/fastloan.tn "
                "asking Rs.2000 to sample.noise@ibl, now site is unresponsive."
            ),
            "complainant_alias": f"Synth_Citizen_{counter - 1:03d}",
            "amount_lost": 2000.0,
            "incident_date": rand_date(),
        }
    )
    ground_truth[ref_timeout] = "noise"

    noise_templates = [
        "Unknown caller +91984007{num:04d} asked for courier re-delivery fee via http://parcel-track-{num}.test. No amount lost.",
        "Suspicious prize message on Instagram @lucky_draw_{num} sharing promo{num}.test and email claim{num}@mail-sim.test.",
        "Customer care search led to helpline-{num}.test with phone +9194440{num:05d}. Refund kettu screen share panna sonnanga, Rs.{amt} lost.",
        "Local lottery SMS from +9197890{num:05d} mentioning lucky{num}@upi; citizen verified with bank and blocked card before loss.",
    ]
    for i in range(78):
        amt = rng.choice([0, 0, 1500, 4200, 9500])
        ref = next_ref()
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[i % len(TN_DISTRICTS)],
                "category_reported": rng.choice(
                    ["Suspicious Call / SMS", "Social Media Impersonation", "Customer Care Fraud"]
                ),
                "sub_category": "Unverified Lead",
                "crime_additional_info": noise_templates[i % len(noise_templates)].format(
                    num=100 + i, amt=amt
                ),
                "complainant_alias": f"Synth_Citizen_{counter - 1:03d}",
                "amount_lost": float(amt),
                "incident_date": rand_date(),
            }
        )
        ground_truth[ref] = "noise"

    assert len(records) == 200, f"Expected 200 complaints, got {len(records)}"
    return records, ground_truth


def generate_synthetic_complaints(seed: int = 2026) -> list[dict[str, Any]]:
    """Backwards-compatible helper returning the 200 synthetic complaints."""
    records, _ = generate_synthetic_complaints_with_truth(seed=seed)
    return records


def export_sample_files(
    records: list[dict[str, Any]], ground_truth: dict[str, str], output_dir: Path
) -> None:
    """Write sample NCRP CSV/XLSX files and ground_truth.json (never read by application)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rename_map = {
        "complaint_ref": "Complaint ID",
        "district": "District",
        "category_reported": "Category",
        "sub_category": "Sub Category",
        "crime_additional_info": "Crime Additional Information",
        "complainant_alias": "Complainant Alias",
        "amount_lost": "Amount Lost",
        "incident_date": "Incident Date",
    }
    full_df = pd.DataFrame(records).rename(columns=rename_map)
    full_df.to_csv(output_dir / "ncrp_200_synthetic.csv", index=False)
    full_df.to_excel(output_dir / "ncrp_200_synthetic.xlsx", index=False)

    upload_rows = []
    for idx in range(1, 11):
        base = dict(records[idx - 1])
        base["complaint_ref"] = f"TN-2026-UP-{idx:03d}"
        upload_rows.append(base)
    upload_df = pd.DataFrame(upload_rows).rename(columns=rename_map)
    upload_df.to_csv(output_dir / "sample_upload_batch.csv", index=False)
    upload_df.to_excel(output_dir / "sample_upload_batch.xlsx", index=False)

    (output_dir / "ground_truth.json").write_text(
        json.dumps(ground_truth, indent=2), encoding="utf-8"
    )


async def seed_database() -> dict[str, int]:
    """Insert synthetic complaints and known domains idempotently."""
    records, ground_truth = generate_synthetic_complaints_with_truth()
    data_dir = settings.data_path
    if not data_dir.exists() and Path(__file__).resolve().parents[2].exists():
        data_dir = Path(__file__).resolve().parents[2] / "data"
    export_sample_files(records, ground_truth, data_dir)

    inserted = 0
    skipped = 0
    domains_inserted = 0
    async with AsyncSessionLocal() as db:
        existing_refs = set(
            (await db.execute(select(Complaint.complaint_ref))).scalars().all()
        )
        missing_records = [r for r in records if r["complaint_ref"] not in existing_refs]
        skipped = len(records) - len(missing_records)

        if missing_records:
            batch = UploadBatch(
                filename="seed_ncrp_200_synthetic.csv",
                file_type="csv",
                row_count=len(missing_records),
                uploaded_by="System Seed",
            )
            db.add(batch)
            await db.flush()

            for rec in missing_records:
                db.add(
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
                        batch_id=batch.id,
                    )
                )
                inserted += 1

        existing_domains = set(
            (await db.execute(select(KnownDomain.domain))).scalars().all()
        )
        for kd in generate_known_domains():
            if kd["domain"] not in existing_domains:
                db.add(KnownDomain(**kd))
                domains_inserted += 1

        if inserted > 0 or domains_inserted > 0:
            await record_audit(
                db,
                actor="System Seed",
                actor_role="admin",
                action="seed_synthetic_dataset",
                entity_type="seed",
                entity_id="synthetic_v1",
                details={
                    "complaints_inserted": inserted,
                    "complaints_skipped": skipped,
                    "known_domains_inserted": domains_inserted,
                },
            )
            await db.commit()

    return {
        "inserted": inserted,
        "skipped": skipped,
        "domains_inserted": domains_inserted,
    }


def generate_hard_mode_complaints_with_truth(
    seed: int = 9021,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Generate a challenging hard-mode dataset with rotating IDs/domains, typos, decoys, and a shared benign domain."""
    rng = random.Random(seed)
    base_date = date(2026, 9, 1)
    records: list[dict[str, Any]] = []
    ground_truth: dict[str, str] = {}
    counter = 1

    def next_ref() -> str:
        nonlocal counter
        ref = f"TN-HARD-{counter:03d}"
        counter += 1
        return ref

    def rand_date(offset_days: int = 0) -> str:
        return (base_date + timedelta(days=offset_days + rng.randint(0, 20))).isoformat()

    # 1. Rotating Campaign A (Investment): Wave 1 vs Wave 2 rotate domain & UPI; share only phone (+919840090001) in most rows, wording-only in a few
    for i in range(10):
        ref = next_ref()
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[i % len(TN_DISTRICTS)],
                "category_reported": "Online Financial Fraud",
                "sub_category": "Fake Investment",
                "crime_additional_info": (
                    f"Joined VIP alpha trading on https://wave1-alpha.test. Paid Rs. {25000 + i*1000} "
                    f"to alpha1@upi after call from +919840090001. Guaranteed 3x weekly profit!"
                ),
                "complainant_alias": f"Hard_Citizen_{counter - 1:03d}",
                "amount_lost": float(25000 + i * 1000),
                "incident_date": rand_date(0),
            }
        )
        ground_truth[ref] = "hard_camp_a_rotating_invest"

    for i in range(10):
        ref = next_ref()
        # 4 complaints omit phone completely (wording-only link) to honestly test missed recall!
        phone_part = " after call from +919840090001" if i < 6 else " via anonymous chat"
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[(i + 3) % len(TN_DISTRICTS)],
                "category_reported": "Online Financial Fraud",
                "sub_category": "Fake Investment",
                "crime_additional_info": (
                    f"Joined VIP alpha trading on https://wave2-beta.test. Paid Rs. {30000 + i*1500} "
                    f"to beta2@okaxis{phone_part}. Guaranteed 3x weekly profit!"
                ),
                "complainant_alias": f"Hard_Citizen_{counter - 1:03d}",
                "amount_lost": float(30000 + i * 1500),
                "incident_date": rand_date(30),
            }
        )
        ground_truth[ref] = "hard_camp_a_rotating_invest"

    # 2. Rotating Campaign B (Job): Wave 1 vs Wave 2 rotate domain & UPI; share only wording in 5 rows and phone in 5
    for i in range(10):
        ref = next_ref()
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[(i + 1) % len(TN_DISTRICTS)],
                "category_reported": "Online Job Fraud",
                "sub_category": "Task Scam",
                "crime_additional_info": (
                    f"Applied for data entry role at https://job-wave1.test. "
                    f"HR desk +919840090002 collected Rs. 3500 registration fee to hr1@ybl."
                ),
                "complainant_alias": f"Hard_Citizen_{counter - 1:03d}",
                "amount_lost": 3500.0,
                "incident_date": rand_date(0),
            }
        )
        ground_truth[ref] = "hard_camp_b_rotating_job"

    for i in range(10):
        ref = next_ref()
        if i < 5:
            narrative = (
                "Applied for data entry role at https://job-wave2.test. "
                "HR desk +919840090002 collected Rs. 4000 registration fee to hr2@ibl."
            )
        else:
            # Wording-only: no shared phone/domain/UPI with Wave 1
            narrative = (
                "Applied for data entry role at https://job-wave2-alt.test. "
                "HR desk collected Rs. 4000 registration fee to hr2alt@ibl."
            )
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[(i + 5) % len(TN_DISTRICTS)],
                "category_reported": "Online Job Fraud",
                "sub_category": "Task Scam",
                "crime_additional_info": narrative,
                "complainant_alias": f"Hard_Citizen_{counter - 1:03d}",
                "amount_lost": 4000.0,
                "incident_date": rand_date(35),
            }
        )
        ground_truth[ref] = "hard_camp_b_rotating_job"

    # 3. Two unrelated campaigns sharing ONE benign/common portal domain (shared-info-portal.test, NOT stoplisted)
    for i in range(12):
        ref = next_ref()
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[i % len(TN_DISTRICTS)],
                "category_reported": "Loan Fraud",
                "sub_category": "Instant Loan",
                "crime_additional_info": (
                    "Instant loan app https://loan-desk-c.test asked processing fee to loan@paytm. "
                    "Eligibility guide referenced https://shared-info-portal.test."
                ),
                "complainant_alias": f"Hard_Citizen_{counter - 1:03d}",
                "amount_lost": 5000.0,
                "incident_date": rand_date(10),
            }
        )
        ground_truth[ref] = "hard_camp_c_loan"

    for i in range(12):
        ref = next_ref()
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[(i + 2) % len(TN_DISTRICTS)],
                "category_reported": "Rental Fraud",
                "sub_category": "Advance Deposit",
                "crime_additional_info": (
                    "Fake flat listing on https://rental-desk-d.test asked advance deposit to rent@okicici. "
                    "Address proof guide referenced https://shared-info-portal.test."
                ),
                "complainant_alias": f"Hard_Citizen_{counter - 1:03d}",
                "amount_lost": 15000.0,
                "incident_date": rand_date(15),
            }
        )
        ground_truth[ref] = "hard_camp_d_rental"

    # 4. Decoy complaints (10) sharing one weak non-stoplisted indicator with Campaign A or B, but NOT belonging to it
    for i in range(10):
        ref = next_ref()
        if i < 5:
            narrative = (
                f"Unrelated courier complaint {i} mentioning https://courier-decoy-{i}.test "
                "and calling the same shared helpline +919840090001 mistakenly listed in a forum post."
            )
        else:
            narrative = (
                f"Unrelated telecom grievance {i} citing email info@common-help-desk.test "
                f"and domain telecom-decoy-{i}.test. No fraud amount lost."
            )
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[i % len(TN_DISTRICTS)],
                "category_reported": "Other / Decoy",
                "sub_category": "Unrelated",
                "crime_additional_info": narrative,
                "complainant_alias": f"Hard_Citizen_{counter - 1:03d}",
                "amount_lost": 0.0,
                "incident_date": rand_date(5),
            }
        )
        ground_truth[ref] = "noise"

    # 5. Noisy / missing indicators / typo complaints (~15% = 16 complaints)
    noisy_texts = [
        "Lost money in online invest app, forgot link and UPI id. Please trace.",
        "Typo link hxxps://wav1-alfa(dot)test? No response after Rs. 12000.",
        "Smaple payment to unknown guy on chat. No number saved.",
        "Panaam pochu, website link theriyala, bankla complaint koduthen.",
        "Paid Rs 5000 to friend referral, no URL or phone provided.",
        "Maybe wavae2-beta.tst? Cannot open now.",
        "Received SMS asking KYC update; deleted message immediately.",
        "Got scam call yesterday evening, call log cleared by mistake.",
    ]
    for i in range(16):
        ref = next_ref()
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[i % len(TN_DISTRICTS)],
                "category_reported": "Suspicious Call / SMS",
                "sub_category": "Incomplete Report",
                "crime_additional_info": noisy_texts[i % len(noisy_texts)],
                "complainant_alias": f"Hard_Citizen_{counter - 1:03d}",
                "amount_lost": float(rng.choice([0, 2000, 5000, 12000])),
                "incident_date": rand_date(20),
            }
        )
        ground_truth[ref] = "noise"

    # 6. Extra single-off noise complaints (10) -> total 100 hard-mode complaints
    for i in range(10):
        ref = next_ref()
        records.append(
            {
                "complaint_ref": ref,
                "district": TN_DISTRICTS[i % len(TN_DISTRICTS)],
                "category_reported": "Social Media Impersonation",
                "sub_category": "Isolated Lead",
                "crime_additional_info": f"Isolated phishing page https://iso-noise-{i}.test and unique{i}@upi.",
                "complainant_alias": f"Hard_Citizen_{counter - 1:03d}",
                "amount_lost": 1000.0,
                "incident_date": rand_date(25),
            }
        )
        ground_truth[ref] = "noise"

    return records, ground_truth


def export_hard_mode_files(
    records: list[dict[str, Any]], ground_truth: dict[str, str], output_dir: Path
) -> None:
    """Write hard-mode CSV and separate ground-truth JSON (never read by app)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rename_map = {
        "complaint_ref": "Complaint ID",
        "district": "District",
        "category_reported": "Category",
        "sub_category": "Sub Category",
        "crime_additional_info": "Crime Additional Information",
        "complainant_alias": "Complainant Alias",
        "amount_lost": "Amount Lost",
        "incident_date": "Incident Date",
    }
    pd.DataFrame(records).rename(columns=rename_map).to_csv(
        output_dir / "hard_mode_dataset.csv", index=False
    )
    (output_dir / "hard_mode_ground_truth.json").write_text(
        json.dumps(ground_truth, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Seed CYBERTRACE synthetic datasets.")
    parser.add_argument(
        "--hard",
        action="store_true",
        help="Generate hard-mode evaluation dataset and hard_mode_ground_truth.json without overwriting easy-mode DB.",
    )
    args = parser.parse_args()
    if args.hard:
        data_dir = settings.data_path
        if not data_dir.exists() and Path(__file__).resolve().parents[2].exists():
            data_dir = Path(__file__).resolve().parents[2] / "data"
        h_recs, h_truth = generate_hard_mode_complaints_with_truth()
        export_hard_mode_files(h_recs, h_truth, data_dir)
        print(f"Hard-mode dataset generated: {len(h_recs)} complaints -> {data_dir / 'hard_mode_dataset.csv'}")
    else:
        summary = asyncio.run(seed_database())
        print(f"Seed complete: {summary}")
