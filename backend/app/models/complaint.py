"""Complaint ingestion and indicator models."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class UploadBatch(Base):
    """Represents a single CSV/XLSX NCRP upload batch."""

    __tablename__ = "upload_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(20), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uploaded_by: Mapped[str] = mapped_column(String(80), nullable=False, default="Inspector Demo")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    complaints: Mapped[list["Complaint"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )


class Complaint(Base):
    """Normalized NCRP-style cybercrime complaint record (synthetic data only)."""

    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_ref: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    district: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    category_reported: Mapped[str] = mapped_column(String(120), nullable=False)
    sub_category: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    crime_additional_info: Mapped[str] = mapped_column(Text, nullable=False)
    complainant_alias: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    amount_lost: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    incident_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="New")
    extraction_mode: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    raw_row: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    batch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("upload_batches.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    batch: Mapped[Optional["UploadBatch"]] = relationship(back_populates="complaints")
    indicators: Mapped[list["Indicator"]] = relationship(
        back_populates="complaint", cascade="all, delete-orphan"
    )


class Indicator(Base):
    """Extracted cyber indicator linked to a complaint."""

    __tablename__ = "indicators"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.id", ondelete="CASCADE"), index=True, nullable=False
    )
    indicator_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    value: Mapped[str] = mapped_column(String(512), nullable=False)
    normalized_value: Mapped[str] = mapped_column(String(512), index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="regex")
    sources: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    offsets: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.9)
    status_label: Mapped[str] = mapped_column(String(32), nullable=False, default="New")
    context_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    complaint: Mapped["Complaint"] = relationship(back_populates="indicators")
