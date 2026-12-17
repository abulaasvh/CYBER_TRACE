"""Tests for Module 1: complaint CSV/XLSX ingestion, validation, and synthetic dataset."""

from io import BytesIO

import pandas as pd
import pytest
from httpx import AsyncClient

from scripts.seed import TN_DISTRICTS, generate_synthetic_complaints


def test_synthetic_dataset_constraints() -> None:
    records = generate_synthetic_complaints()
    assert len(records) == 200
    districts = {r["district"] for r in records}
    assert districts == set(TN_DISTRICTS)
    demo = next(r for r in records if r["complaint_ref"] == "TN-2026-001")
    assert "invest-example.test" in demo["crime_additional_info"]
    assert "sample@upi" in demo["crime_additional_info"]


@pytest.mark.asyncio
async def test_csv_preview_and_upload_and_duplicate_skip(client: AsyncClient) -> None:
    csv_data = (
        "Complaint ID,District,Category,Crime Additional Information,Amount Lost,Incident Date\n"
        "TN-TEST-001,Chennai,Financial Fraud,Paid Rs 5000 via https://invest-example.test to sample@upi,5000,2026-11-01\n"
        "TN-TEST-002,Madurai,Job Fraud,Fake job link https://tn-govt-jobs-portal.test,3500,2026-11-02\n"
    ).encode("utf-8")

    # Preview mode should validate without saving
    preview_res = await client.post(
        "/complaints/upload?preview=true",
        files={"file": ("sample.csv", csv_data, "text/csv")},
    )
    assert preview_res.status_code == 200
    preview_json = preview_res.json()
    assert preview_json["is_valid"] is True
    assert preview_json["total_rows"] == 2
    assert len(preview_json["preview_rows"]) == 2

    # Verify DB is still empty
    list_empty = await client.get("/complaints")
    assert list_empty.status_code == 200
    assert list_empty.json()["total"] == 0

    # Commit upload
    commit_res = await client.post(
        "/complaints/upload",
        files={"file": ("sample.csv", csv_data, "text/csv")},
    )
    assert commit_res.status_code == 200
    commit_json = commit_res.json()
    assert commit_json["inserted_count"] == 2
    assert commit_json["skipped_duplicates"] == 0

    # Re-upload same CSV -> duplicates skipped cleanly
    dup_res = await client.post(
        "/complaints/upload",
        files={"file": ("sample.csv", csv_data, "text/csv")},
    )
    assert dup_res.status_code == 200
    assert dup_res.json()["inserted_count"] == 0
    assert dup_res.json()["skipped_duplicates"] == 2

    # List & filter by district
    filtered = await client.get("/complaints?district=Madurai")
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["complaint_ref"] == "TN-TEST-002"


@pytest.mark.asyncio
async def test_xlsx_upload_and_missing_column_validation(client: AsyncClient) -> None:
    df = pd.DataFrame(
        [
            {
                "Complaint ID": "TN-XLSX-01",
                "District": "Coimbatore",
                "Category": "Phishing",
                "Crime Additional Information": "Clicked https://icici-verify-secure.test",
                "Amount Lost": 15000,
            }
        ]
    )
    buf = BytesIO()
    df.to_excel(buf, index=False, engine="openpyxl")
    xlsx_bytes = buf.getvalue()

    res = await client.post(
        "/complaints/upload",
        files={
            "file": (
                "ncrp.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res.status_code == 200
    assert res.json()["inserted_count"] == 1

    # Invalid file missing Crime Additional Information
    bad_csv = b"Complaint ID,District\nTN-BAD-1,Salem\n"
    bad_res = await client.post(
        "/complaints/upload?preview=true",
        files={"file": ("bad.csv", bad_csv, "text/csv")},
    )
    assert bad_res.status_code == 200
    assert bad_res.json()["is_valid"] is False
    assert "crime_additional_info" in bad_res.json()["missing_required_columns"]
