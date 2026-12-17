"""CSV/XLSX NCRP complaint parsing, column validation, and database ingestion."""

from io import BytesIO
import re
from typing import Any

import pandas as pd
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.models.complaint import Complaint, UploadBatch
from app.schemas.complaints import (
    ComplaintPreviewRow,
    UploadCommitResponse,
    UploadPreviewResponse,
)
from app.services.audit import record_audit

COLUMN_ALIASES: dict[str, list[str]] = {
    "complaint_ref": [
        "complaint_ref",
        "complaint id",
        "complaint_id",
        "acknowledgement no",
        "ack no",
        "ncrp id",
        "reference id",
        "ref",
    ],
    "district": ["district", "city", "police district", "tn district"],
    "category_reported": ["category", "category_reported", "crime category", "complaint category"],
    "sub_category": ["sub category", "sub_category", "subcategory", "crime sub category"],
    "crime_additional_info": [
        "crime additional information",
        "crime_additional_info",
        "additional information",
        "narrative",
        "description",
        "details",
    ],
    "complainant_alias": ["complainant alias", "complainant_alias", "reporter alias", "alias"],
    "amount_lost": ["amount lost", "amount_lost", "loss amount", "fraud amount", "amount"],
    "incident_date": ["incident date", "incident_date", "date", "reported date"],
}

REQUIRED_CANONICAL_FIELDS = ["complaint_ref", "crime_additional_info"]


def _normalize_header(col: Any) -> str:
    return re.sub(r"\s+", " ", str(col).strip().lower()).replace("_", " ")


def _map_columns(columns: list[str]) -> dict[str, str]:
    """Map raw dataframe column names to canonical field names."""
    normalized_lookup = {_normalize_header(c): c for c in columns}
    normalized_lookup_underscore = {str(c).strip().lower(): c for c in columns}

    mapping: dict[str, str] = {}
    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            alias_space = _normalize_header(alias)
            if alias_space in normalized_lookup:
                mapping[canonical] = normalized_lookup[alias_space]
                break
            if alias in normalized_lookup_underscore:
                mapping[canonical] = normalized_lookup_underscore[alias]
                break
    return mapping


def parse_upload_dataframe(filename: str, content: bytes) -> pd.DataFrame:
    """Parse uploaded CSV or XLSX bytes into a Pandas DataFrame."""
    lower = filename.lower()
    buffer = BytesIO(content)
    try:
        if lower.endswith(".csv"):
            df = pd.read_csv(buffer, dtype=str, keep_default_na=False)
        elif lower.endswith(".xlsx"):
            df = pd.read_excel(buffer, engine="openpyxl", dtype=str, keep_default_na=False)
        else:
            raise HTTPException(
                status_code=400,
                detail="Unsupported file format. Please upload a .csv or .xlsx file.",
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse file: {exc}") from exc

    if df.empty:
        raise HTTPException(status_code=400, detail="Uploaded file contains no rows.")
    return df


def _clean_float(val: Any) -> float | None:
    if val is None:
        return None
    text = str(val).strip().replace(",", "").replace("₹", "").replace("INR", "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _extract_rows(df: pd.DataFrame) -> tuple[dict[str, str], list[str], list[str], list[ComplaintPreviewRow]]:
    detected_columns = [str(c) for c in df.columns]
    mapping = _map_columns(detected_columns)
    missing = [field for field in REQUIRED_CANONICAL_FIELDS if field not in mapping]

    validation_errors: list[str] = []
    if missing:
        friendly = {
            "complaint_ref": "Complaint ID",
            "crime_additional_info": "Crime Additional Information",
        }
        missing_names = [friendly.get(m, m) for m in missing]
        validation_errors.append(
            f"Missing required column(s): {', '.join(missing_names)}."
        )
        return mapping, missing, validation_errors, []

    rows: list[ComplaintPreviewRow] = []
    for idx, record in df.iterrows():
        ref = str(record.get(mapping["complaint_ref"], "")).strip()
        narrative = str(record.get(mapping["crime_additional_info"], "")).strip()
        if not ref:
            validation_errors.append(f"Row {idx + 2}: Empty Complaint ID.")
            continue
        if not narrative:
            validation_errors.append(f"Row {idx + 2} ({ref}): Empty Crime Additional Information.")
            continue

        district = str(record.get(mapping.get("district", ""), "")).strip() or "Chennai"
        category = str(record.get(mapping.get("category_reported", ""), "")).strip() or "Online Cyber Fraud"
        sub_category = str(record.get(mapping.get("sub_category", ""), "")).strip() or None
        alias = str(record.get(mapping.get("complainant_alias", ""), "")).strip() or None
        amount = _clean_float(record.get(mapping.get("amount_lost", ""), None))
        incident_date = str(record.get(mapping.get("incident_date", ""), "")).strip() or None

        rows.append(
            ComplaintPreviewRow(
                complaint_ref=ref,
                district=district,
                category_reported=category,
                sub_category=sub_category,
                crime_additional_info=narrative,
                complainant_alias=alias,
                amount_lost=amount,
                incident_date=incident_date,
            )
        )

    return mapping, missing, validation_errors, rows


def build_upload_preview(filename: str, content: bytes) -> UploadPreviewResponse:
    """Validate and preview uploaded CSV/XLSX without saving to database."""
    df = parse_upload_dataframe(filename, content)
    file_type = "xlsx" if filename.lower().endswith(".xlsx") else "csv"
    detected_columns = [str(c) for c in df.columns]
    _, missing, validation_errors, rows = _extract_rows(df)

    return UploadPreviewResponse(
        filename=filename,
        file_type=file_type,
        total_rows=len(df),
        detected_columns=detected_columns,
        missing_required_columns=missing,
        validation_errors=validation_errors[:25],
        is_valid=len(missing) == 0 and len(rows) > 0,
        preview_rows=rows[:10],
    )


async def commit_upload(
    db: AsyncSession,
    *,
    filename: str,
    content: bytes,
    actor: ActorContext,
) -> UploadCommitResponse:
    """Validate and persist uploaded complaints, skipping duplicate complaint_refs."""
    df = parse_upload_dataframe(filename, content)
    file_type = "xlsx" if filename.lower().endswith(".xlsx") else "csv"
    _, missing, validation_errors, rows = _extract_rows(df)

    if missing or not rows:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "File validation failed.",
                "missing_required_columns": missing,
                "errors": validation_errors[:25],
            },
        )

    batch = UploadBatch(
        filename=filename,
        file_type=file_type,
        row_count=len(rows),
        uploaded_by=actor.name,
    )
    db.add(batch)
    await db.flush()

    existing_refs_result = await db.execute(
        select(Complaint.complaint_ref).where(
            Complaint.complaint_ref.in_([r.complaint_ref for r in rows])
        )
    )
    existing_refs = set(existing_refs_result.scalars().all())

    inserted_count = 0
    skipped_duplicates = 0
    seen_in_file: set[str] = set()

    raw_records = df.to_dict(orient="records")
    raw_by_ref: dict[str, dict[str, Any]] = {}
    mapping = _map_columns([str(c) for c in df.columns])
    ref_col = mapping["complaint_ref"]
    for rec in raw_records:
        key = str(rec.get(ref_col, "")).strip()
        if key and key not in raw_by_ref:
            raw_by_ref[key] = {str(k): str(v) for k, v in rec.items()}

    for row in rows:
        if row.complaint_ref in existing_refs or row.complaint_ref in seen_in_file:
            skipped_duplicates += 1
            continue
        seen_in_file.add(row.complaint_ref)
        complaint = Complaint(
            complaint_ref=row.complaint_ref,
            district=row.district,
            category_reported=row.category_reported,
            sub_category=row.sub_category,
            crime_additional_info=row.crime_additional_info,
            complainant_alias=row.complainant_alias,
            amount_lost=row.amount_lost,
            incident_date=row.incident_date,
            status="New",
            raw_row=raw_by_ref.get(row.complaint_ref),
            batch_id=batch.id,
        )
        db.add(complaint)
        inserted_count += 1

    await record_audit(
        db,
        actor=actor.name,
        actor_role=actor.role,
        action="upload_complaints",
        entity_type="upload_batch",
        entity_id=str(batch.id),
        details={
            "filename": filename,
            "file_type": file_type,
            "total_rows": len(df),
            "inserted_count": inserted_count,
            "skipped_duplicates": skipped_duplicates,
        },
    )
    await db.commit()

    return UploadCommitResponse(
        batch_id=batch.id,
        filename=filename,
        file_type=file_type,
        total_rows=len(df),
        inserted_count=inserted_count,
        skipped_duplicates=skipped_duplicates,
        errors=validation_errors[:25],
    )
