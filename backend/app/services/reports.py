"""Module 8: Investigation timelines, CSV/XLSX exports, and draft Section 79(3)(b) notices."""

from datetime import datetime, timezone
import io
from pathlib import Path
from typing import Any, Optional
import uuid

from docx import Document as DocxDocument
from fastapi import HTTPException
import openpyxl
from openpyxl.styles import Font, PatternFill
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import ActorContext
from app.core.config import settings
from app.core.integrity import sha256_bytes
from app.models.complaint import Complaint, Indicator
from app.models.governance import (
    DraftNotice,
    RiskAssessment,
    Verification,
    VerificationHistory,
)
from app.models.intelligence import Campaign, DomainIntel, WebsiteScan
from app.services.audit import record_audit
from app.services.config_loader import load_yaml_config
from app.services.domain_intel import evaluate_blacklist_status
from app.services.evidence import append_evidence_record
from app.services.risk import build_consolidated_records

DRAFT_BANNER = "DRAFT - for officer review and legal vetting"


def _render_placeholders(text: str, ctx: dict[str, str]) -> str:
    out = text
    for k, v in ctx.items():
        out = out.replace(f"{{{{ {k} }}}}", str(v))
        out = out.replace(f"{{{{{k}}}}}", str(v))
    return out


def _load_notice_templates() -> dict[str, Any]:
    try:
        return load_yaml_config("notice_templates/notices.yaml")
    except FileNotFoundError:
        return {
            "disclaimer_banner": DRAFT_BANNER,
            "legal_review_note": (
                "[PLACEHOLDER - LEGAL VETTING REQUIRED: Cyber Crime Wing legal counsel must "
                "supply and approve the official statutory wording.]"
            ),
            "default_template": {
                "subject": "DRAFT Notice - {{ domain }} ({{ verified_category }})",
                "opening": "[EDITABLE LEGAL OPENING PLACEHOLDER for {{ intermediary }}.]",
                "justification": "Verified resource {{ url }} ({{ domain }}) under {{ verified_category }}.",
                "action_requested": "[EDITABLE ACTION REQUEST PLACEHOLDER for {{ intermediary }}.]",
                "closing": "Officer: {{ requesting_officer }} | Date: {{ notice_date }}",
            },
            "categories": {},
        }


async def build_website_timeline(db: AsyncSession, scan_id: int) -> dict[str, Any]:
    """Chronological timeline for a website scan distinguishing reported vs captured times."""
    scan = (await db.execute(select(WebsiteScan).where(WebsiteScan.id == scan_id))).scalar_one_or_none()
    if scan is None:
        raise HTTPException(status_code=404, detail=f"Scan {scan_id} not found.")

    events: list[dict[str, Any]] = []

    if scan.complaint_id:
        comp = (await db.execute(select(Complaint).where(Complaint.id == scan.complaint_id))).scalar_one_or_none()
        if comp:
            rep_ts = comp.incident_date or comp.created_at.isoformat()
            events.append(
                {
                    "event": "Complaint received",
                    "time_label": "Reported Time",
                    "timestamp": rep_ts,
                    "detail": f"{comp.complaint_ref} ({comp.district}, {comp.category_reported})",
                    "source": "NCRP complaint record",
                }
            )
            inds = (
                await db.execute(select(Indicator).where(Indicator.complaint_id == comp.id).limit(5))
            ).scalars().all()
            if inds:
                events.append(
                    {
                        "event": "Indicators extracted",
                        "time_label": "Captured Time",
                        "timestamp": comp.created_at.isoformat(),
                        "detail": f"{len(inds)}+ indicator(s) extracted (e.g. {inds[0].normalized_value})",
                        "source": "Extraction pipeline",
                    }
                )

    events.append(
        {
            "event": "Website scan captured",
            "time_label": "Captured Time",
            "timestamp": scan.scanned_at.isoformat(),
            "detail": f"{scan.original_url} -> HTTP {scan.http_status or 'N/A'} ({scan.failure_reason or 'ok'})",
            "source": f"scan:{scan.id}",
        }
    )

    from urllib.parse import urlparse

    dom = (urlparse(scan.final_url or scan.original_url).hostname or "").lower()
    if dom:
        intel = (await db.execute(select(DomainIntel).where(DomainIntel.domain == dom))).scalar_one_or_none()
        if intel:
            events.append(
                {
                    "event": "Domain intelligence retrieved",
                    "time_label": "Captured Time",
                    "timestamp": intel.retrieved_at.isoformat(),
                    "detail": f"Mode={intel.lookup_mode}, Registrar={intel.registrar or 'N/A'}, Age={intel.domain_age_days} days",
                    "source": intel.source,
                }
            )
        bl = await evaluate_blacklist_status(db, dom)
        events.append(
            {
                "event": "Blacklist status evaluated",
                "time_label": "Captured Time",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "detail": f"Status={bl.status} ({bl.source})",
                "source": bl.source,
            }
        )

    assess = (
        await db.execute(select(RiskAssessment).where(RiskAssessment.scan_id == scan.id))
    ).scalar_one_or_none()
    if assess:
        events.append(
            {
                "event": "AI risk assessment generated",
                "time_label": "Captured Time",
                "timestamp": assess.computed_at.isoformat(),
                "detail": f"{assess.ai_website_type} | {assess.score_percentage}% ({assess.risk_level})",
                "source": f"assessment:{assess.id}",
            }
        )
        hist_rows = (
            await db.execute(
                select(VerificationHistory)
                .where(VerificationHistory.assessment_id == assess.id)
                .order_by(VerificationHistory.created_at.asc())
            )
        ).scalars().all()
        for h in hist_rows:
            events.append(
                {
                    "event": f"Verification: {h.action}",
                    "time_label": "Captured Time",
                    "timestamp": h.created_at.isoformat(),
                    "detail": f"By {h.actor} ({h.actor_role}). {h.remarks or ''}".strip(),
                    "source": f"verification_history:{h.id}",
                }
            )
        notices = (
            await db.execute(
                select(DraftNotice)
                .where(DraftNotice.assessment_id == assess.id)
                .order_by(DraftNotice.created_at.asc())
            )
        ).scalars().all()
        for n in notices:
            events.append(
                {
                    "event": "Draft Section 79(3)(b) notice generated",
                    "time_label": "Captured Time",
                    "timestamp": n.created_at.isoformat(),
                    "detail": f"Notice #{n.id} ({n.format.upper()}) by {n.generated_by}, SHA-256 {n.file_sha256[:12]}...",
                    "source": f"notice:{n.id}",
                }
            )

    events.sort(key=lambda e: str(e.get("timestamp", "")))
    return {"website_id": scan_id, "domain": dom, "events": events}


async def build_campaign_timeline(db: AsyncSession, campaign_id: int) -> dict[str, Any]:
    camp = (await db.execute(select(Campaign).where(Campaign.id == campaign_id))).scalar_one_or_none()
    if camp is None:
        raise HTTPException(status_code=404, detail=f"Campaign {campaign_id} not found.")

    member_ids = [int(x) for x in (camp.member_complaint_ids or [])]
    events: list[dict[str, Any]] = []
    if member_ids:
        comps = (
            await db.execute(select(Complaint).where(Complaint.id.in_(member_ids)).order_by(Complaint.id.asc()))
        ).scalars().all()
        for c in comps:
            rep_ts = c.incident_date or c.created_at.isoformat()
            events.append(
                {
                    "event": "Complaint received",
                    "time_label": "Reported Time",
                    "timestamp": rep_ts,
                    "detail": f"{c.complaint_ref} ({c.district})",
                    "source": "NCRP complaint record",
                }
            )
        scans = (
            await db.execute(select(WebsiteScan).where(WebsiteScan.complaint_id.in_(member_ids)))
        ).scalars().all()
        for s in scans:
            events.append(
                {
                    "event": "Website scan captured",
                    "time_label": "Captured Time",
                    "timestamp": s.scanned_at.isoformat(),
                    "detail": f"{s.original_url} (HTTP {s.http_status or 'N/A'})",
                    "source": f"scan:{s.id}",
                }
            )

    events.sort(key=lambda e: str(e.get("timestamp", "")))
    return {"campaign_id": campaign_id, "campaign_name": camp.name, "events": events}


async def export_consolidated_records(
    db: AsyncSession,
    *,
    fmt: str,
    actor: ActorContext,
    district: Optional[str] = None,
    risk_level: Optional[str] = None,
    verification_status: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> tuple[bytes, str, str]:
    """Export filtered Section C consolidated records to CSV or formatted XLSX (with Red Flags sheet)."""
    rows = await build_consolidated_records(db)

    # Optional district lookup
    comp_ids = [r.complaint_id for r in rows if r.complaint_id is not None]
    dist_map: dict[int, str] = {}
    if comp_ids:
        for cid, dist in (
            await db.execute(select(Complaint.id, Complaint.district).where(Complaint.id.in_(comp_ids)))
        ).all():
            dist_map[cid] = dist

    filtered = []
    for r in rows:
        d_val = dist_map.get(r.complaint_id) if r.complaint_id else None
        if district and (not d_val or d_val.lower() != district.strip().lower()):
            continue
        if risk_level and r.risk_level.lower() != risk_level.strip().lower():
            continue
        if verification_status and r.human_verification.lower() != verification_status.strip().lower():
            continue
        ts_str = r.evidence_timestamp.isoformat() if r.evidence_timestamp else ""
        if date_from and ts_str and ts_str < date_from:
            continue
        if date_to and ts_str and ts_str[:10] > date_to[:10]:
            continue
        filtered.append((r, d_val or ""))

    data_dicts = [
        {
            "Complaint ID": r.complaint_ref or r.complaint_id or "",
            "District": d_val,
            "URL": r.url,
            "Final URL": r.final_url or "",
            "Domain": r.domain,
            "Website Type (AI)": r.website_type,
            "Verified Classification": r.fraud_type,
            "Blacklist Status": r.blacklist_status,
            "Blacklist Source": r.blacklist_source or "",
            "Domain Age (days)": r.domain_age_days if r.domain_age_days is not None else "",
            "Hosting / IP": r.hosting_ip or "",
            "Payment Mode": ", ".join(r.payment_mode),
            "Payment Gateway": r.payment_gateway or "",
            "Anonymous Transfer": "Yes" if r.anonymous_transfer else "No",
            "Suspicious Payment": "Yes" if r.suspicious_payment else "No",
            "Payment Red Flags": r.payment_red_flags,
            "Website Red Flags": r.website_red_flags,
            "Red-Flag Percentage": r.red_flag_percentage,
            "Risk Level": r.risk_level,
            "AI Confidence": r.ai_confidence,
            "Evidence Available": ", ".join(r.evidence_available),
            "Human Verification": r.human_verification,
            "Reviewer Remarks": r.reviewer_remarks or "",
            "Action Recommended": r.action_recommended,
            "Evidence Timestamp": r.evidence_timestamp.isoformat() if r.evidence_timestamp else "",
        }
        for r, d_val in filtered
    ]

    await record_audit(
        db,
        actor=actor.name,
        actor_role=actor.role,
        action=f"export_{fmt}",
        entity_type="consolidated_records",
        entity_id="all",
        details={
            "row_count": len(data_dicts),
            "filters": {
                "district": district,
                "risk_level": risk_level,
                "verification_status": verification_status,
                "date_from": date_from,
                "date_to": date_to,
            },
        },
    )
    await db.commit()

    df = pd.DataFrame(data_dicts)
    if fmt.lower() == "csv":
        buf = io.StringIO()
        df.to_csv(buf, index=False)
        return buf.getvalue().encode("utf-8"), "text/csv", "cybertrace_consolidated_records.csv"

    # XLSX with formatted header row + second sheet for red flags
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Consolidated Records"
    headers = list(data_dicts[0].keys()) if data_dicts else [
        "Complaint ID", "District", "URL", "Final URL", "Domain", "Website Type (AI)",
        "Verified Classification", "Blacklist Status", "Blacklist Source", "Domain Age (days)",
        "Hosting / IP", "Payment Mode", "Payment Gateway", "Anonymous Transfer",
        "Suspicious Payment", "Payment Red Flags", "Website Red Flags", "Red-Flag Percentage",
        "Risk Level", "AI Confidence", "Evidence Available", "Human Verification",
        "Reviewer Remarks", "Action Recommended", "Evidence Timestamp",
    ]
    ws.append(headers)
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
    for row_dict in data_dicts:
        ws.append([row_dict.get(h, "") for h in headers])

    # Second sheet: red flags with reasons
    ws2 = wb.create_sheet(title="Red Flags")
    rf_headers = ["Assessment ID", "Domain", "Rule ID", "Category", "Description", "Weight", "Reason", "Evidence Reference"]
    ws2.append(rf_headers)
    for col_idx in range(1, len(rf_headers) + 1):
        cell = ws2.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font

    assess_ids = [r.assessment_id for r, _ in filtered]
    if assess_ids:
        assesses = (
            await db.execute(select(RiskAssessment).where(RiskAssessment.id.in_(assess_ids)))
        ).scalars().all()
        for a in assesses:
            for rule in (a.triggered_rules or []):
                if isinstance(rule, dict) and rule.get("triggered"):
                    ws2.append(
                        [
                            a.id,
                            a.domain or "",
                            rule.get("id", ""),
                            rule.get("category", ""),
                            rule.get("description", ""),
                            rule.get("weight", 0),
                            rule.get("reason", ""),
                            rule.get("evidence_ref", ""),
                        ]
                    )

    out_buf = io.BytesIO()
    wb.save(out_buf)
    return (
        out_buf.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "cybertrace_consolidated_records.xlsx",
    )


def _build_pdf_bytes(notice_ctx: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2.2 * cm,
        bottomMargin=2 * cm,
    )
    styles = getSampleStyleSheet()
    banner_style = ParagraphStyle(
        "DraftBanner",
        parent=styles["Heading3"],
        textColor=colors.HexColor("#991B1B"),
        backColor=colors.HexColor("#FEE2E2"),
        borderPadding=6,
        spaceAfter=10,
    )
    note_style = ParagraphStyle(
        "LegalNote",
        parent=styles["BodyText"],
        textColor=colors.HexColor("#92400E"),
        backColor=colors.HexColor("#FEF3C7"),
        borderPadding=6,
        fontSize=9,
        spaceAfter=10,
    )
    label_style = ParagraphStyle("Label", parent=styles["BodyText"], fontName="Helvetica-Bold", fontSize=10)

    def _draw_page_decor(canvas, _doc):
        canvas.saveState()
        canvas.setFont("Helvetica-Bold", 9)
        canvas.setFillColor(colors.HexColor("#991B1B"))
        canvas.drawCentredString(A4[0] / 2, A4[1] - 1.2 * cm, DRAFT_BANNER)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawCentredString(
            A4[0] / 2,
            1.1 * cm,
            f"{DRAFT_BANNER} | Evidence SHA-256: {notice_ctx['evidence_sha256'][:24]}...",
        )
        canvas.restoreState()

    story = [
        Paragraph(DRAFT_BANNER, banner_style),
        Paragraph(notice_ctx["subject"], styles["Title"]),
        Spacer(1, 6),
        Paragraph(notice_ctx["legal_review_note"], note_style),
        Spacer(1, 6),
    ]

    meta_table = Table(
        [
            ["Recipient Intermediary", notice_ctx["intermediary"]],
            ["URL / Resource", notice_ctx["url"]],
            ["Domain", notice_ctx["domain"]],
            ["Verified Category", notice_ctx["verified_category"]],
            ["Reference Complaint(s)", notice_ctx["complaint_refs"]],
            ["Evidence SHA-256", notice_ctx["evidence_sha256"]],
            ["Evidence Timestamp (UTC)", notice_ctx["evidence_timestamp"]],
            ["Requesting Officer", notice_ctx["requesting_officer"]],
            ["Date", notice_ctx["notice_date"]],
        ],
        colWidths=[5.2 * cm, 11.3 * cm],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 12))

    story.append(Paragraph("Opening (Editable Placeholder)", label_style))
    story.append(Paragraph(notice_ctx["opening"], styles["BodyText"]))
    story.append(Spacer(1, 8))

    story.append(Paragraph("Category-Based Justification", label_style))
    story.append(Paragraph(notice_ctx["justification"], styles["BodyText"]))
    story.append(Spacer(1, 8))

    story.append(Paragraph("Reviewer-Confirmed Red Flags", label_style))
    flags = notice_ctx["confirmed_flags"]
    if flags:
        flag_rows = [["Rule ID", "Description", "Reason"]] + [
            [f.get("id", ""), f.get("description", ""), f.get("reason", "")] for f in flags
        ]
        ft = Table(flag_rows, colWidths=[3.0 * cm, 5.5 * cm, 8.0 * cm])
        ft.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(ft)
    else:
        story.append(Paragraph("No confirmed red flags attached.", styles["BodyText"]))

    story.append(Spacer(1, 10))
    story.append(Paragraph("Requested Action (Editable Placeholder)", label_style))
    story.append(Paragraph(notice_ctx["action_requested"], styles["BodyText"]))
    story.append(Spacer(1, 8))
    story.append(Paragraph("Closing (Editable Placeholder)", label_style))
    story.append(Paragraph(notice_ctx["closing"], styles["BodyText"]))

    doc.build(story, onFirstPage=_draw_page_decor, onLaterPages=_draw_page_decor)
    return buf.getvalue()


def _build_docx_bytes(notice_ctx: dict[str, Any]) -> bytes:
    doc = DocxDocument()
    hdr = doc.sections[0].header.paragraphs[0]
    hdr.text = DRAFT_BANNER
    ftr = doc.sections[0].footer.paragraphs[0]
    ftr.text = f"{DRAFT_BANNER} | Evidence SHA-256: {notice_ctx['evidence_sha256']}"

    doc.add_heading(DRAFT_BANNER, level=2)
    doc.add_heading(notice_ctx["subject"], level=1)
    doc.add_paragraph(notice_ctx["legal_review_note"])

    tbl = doc.add_table(rows=0, cols=2)
    for label, val in [
        ("Recipient Intermediary", notice_ctx["intermediary"]),
        ("URL / Resource", notice_ctx["url"]),
        ("Domain", notice_ctx["domain"]),
        ("Verified Category", notice_ctx["verified_category"]),
        ("Reference Complaint(s)", notice_ctx["complaint_refs"]),
        ("Evidence SHA-256", notice_ctx["evidence_sha256"]),
        ("Evidence Timestamp (UTC)", notice_ctx["evidence_timestamp"]),
        ("Requesting Officer", notice_ctx["requesting_officer"]),
        ("Date", notice_ctx["notice_date"]),
    ]:
        row_cells = tbl.add_row().cells
        row_cells[0].text = str(label)
        row_cells[1].text = str(val)

    doc.add_heading("Opening (Editable Placeholder)", level=2)
    doc.add_paragraph(notice_ctx["opening"])
    doc.add_heading("Category-Based Justification", level=2)
    doc.add_paragraph(notice_ctx["justification"])
    doc.add_heading("Reviewer-Confirmed Red Flags", level=2)
    for f in notice_ctx["confirmed_flags"]:
        doc.add_paragraph(f"- [{f.get('id', '')}] {f.get('description', '')}: {f.get('reason', '')}")
    doc.add_heading("Requested Action (Editable Placeholder)", level=2)
    doc.add_paragraph(notice_ctx["action_requested"])
    doc.add_heading("Closing (Editable Placeholder)", level=2)
    doc.add_paragraph(notice_ctx["closing"])

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


async def generate_draft_notice(
    db: AsyncSession,
    *,
    assessment_id: int,
    intermediary: str,
    fmt: str,
    actor: ActorContext,
) -> DraftNotice:
    """Generate a gated draft Section 79(3)(b) notice (supervisor/admin only)."""
    if actor.role not in {"supervisor", "admin"}:
        raise HTTPException(
            status_code=403,
            detail="Only a supervisor or admin may generate draft Section 79(3)(b) notices.",
        )

    assess = (
        await db.execute(select(RiskAssessment).where(RiskAssessment.id == assessment_id))
    ).scalar_one_or_none()
    if assess is None:
        raise HTTPException(status_code=404, detail=f"Assessment {assessment_id} not found.")

    ver = (
        await db.execute(select(Verification).where(Verification.assessment_id == assessment_id))
    ).scalar_one_or_none()
    if ver is None or ver.decision not in {"Confirmed", "Modified"}:
        raise HTTPException(
            status_code=400,
            detail="Notice generation blocked: assessment must be Confirmed or Modified by a human reviewer.",
        )
    if not ver.supervisor_approved:
        raise HTTPException(
            status_code=400,
            detail="Notice generation blocked: supervisor approval is required before generating a draft notice.",
        )

    scan = (
        await db.execute(select(WebsiteScan).where(WebsiteScan.id == assess.scan_id))
    ).scalar_one_or_none() if assess.scan_id else None
    comp = (
        await db.execute(select(Complaint).where(Complaint.id == assess.complaint_id))
    ).scalar_one_or_none() if assess.complaint_id else None

    verified_category = ver.final_category or assess.ai_website_type
    confirmed_ids = set(ver.confirmed_flag_ids or [])
    confirmed_flags = [
        r
        for r in (assess.triggered_rules or [])
        if isinstance(r, dict) and r.get("triggered") and str(r.get("id", "")) in confirmed_ids
    ]

    ev_sha = (scan.screenshot_sha256 or scan.html_sha256) if scan else None
    ev_sha = ev_sha or "N/A"
    ev_ts = scan.scanned_at.isoformat() if scan else assess.computed_at.isoformat()
    notice_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    complaint_refs = comp.complaint_ref if comp else "N/A"
    dom = assess.domain or "unknown"
    url = scan.original_url if scan else dom

    tpl_all = _load_notice_templates()
    default_tpl = tpl_all.get("default_template", {}) or {}
    cat_tpl = (tpl_all.get("categories", {}) or {}).get(verified_category, {}) or {}

    ctx_str = {
        "intermediary": intermediary or "[Intermediary Name Placeholder]",
        "url": url,
        "domain": dom,
        "verified_category": verified_category,
        "complaint_refs": complaint_refs,
        "evidence_sha256": ev_sha,
        "evidence_timestamp": ev_ts,
        "requesting_officer": f"{actor.name} ({actor.role})",
        "notice_date": notice_date,
    }
    notice_ctx = {
        **ctx_str,
        "subject": _render_placeholders(str(cat_tpl.get("subject") or default_tpl.get("subject", "")), ctx_str),
        "opening": _render_placeholders(str(cat_tpl.get("opening") or default_tpl.get("opening", "")), ctx_str),
        "justification": _render_placeholders(
            str(cat_tpl.get("justification") or default_tpl.get("justification", "")), ctx_str
        ),
        "action_requested": _render_placeholders(
            str(cat_tpl.get("action_requested") or default_tpl.get("action_requested", "")), ctx_str
        ),
        "closing": _render_placeholders(str(cat_tpl.get("closing") or default_tpl.get("closing", "")), ctx_str),
        "legal_review_note": str(tpl_all.get("legal_review_note", "")),
        "confirmed_flags": confirmed_flags,
    }

    clean_fmt = "docx" if fmt.lower() == "docx" else "pdf"
    file_bytes = _build_docx_bytes(notice_ctx) if clean_fmt == "docx" else _build_pdf_bytes(notice_ctx)
    file_hash = sha256_bytes(file_bytes)

    notices_dir = settings.evidence_path / "notices"
    notices_dir.mkdir(parents=True, exist_ok=True)
    file_path = notices_dir / f"notice_{dom}_{uuid.uuid4().hex[:8]}.{clean_fmt}"
    file_path.write_bytes(file_bytes)

    notice = DraftNotice(
        assessment_id=assess.id,
        complaint_id=assess.complaint_id,
        domain=dom,
        verified_category=verified_category,
        intermediary=ctx_str["intermediary"],
        format=clean_fmt,
        file_path=str(file_path),
        file_sha256=file_hash,
        evidence_sha256=ev_sha if ev_sha != "N/A" else None,
        confirmed_flags_json=confirmed_flags,
        generated_by=actor.name,
    )
    db.add(notice)
    await db.flush()

    await append_evidence_record(
        db,
        complaint_id=assess.complaint_id,
        scan_id=assess.scan_id,
        artifact_type=f"draft_notice_{clean_fmt}",
        file_path=str(file_path),
        sha256=file_hash,
        source_ref=f"notice:{notice.id}",
        metadata_json={"assessment_id": assess.id, "verified_category": verified_category},
    )
    await record_audit(
        db,
        actor=actor.name,
        actor_role=actor.role,
        action="generate_draft_notice",
        entity_type="draft_notice",
        entity_id=str(notice.id),
        details={
            "assessment_id": assess.id,
            "domain": dom,
            "verified_category": verified_category,
            "format": clean_fmt,
            "file_sha256": file_hash,
            "confirmed_flag_count": len(confirmed_flags),
        },
    )
    await db.commit()
    await db.refresh(notice)
    return notice
