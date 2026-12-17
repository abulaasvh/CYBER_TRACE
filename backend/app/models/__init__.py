"""SQLAlchemy 2 declarative base and model registry."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared declarative base for all CYBERTRACE ORM models."""


from app.models.complaint import Complaint, Indicator, UploadBatch  # noqa: E402, F401
from app.models.intelligence import (  # noqa: E402, F401
    Campaign,
    CorrelationEdge,
    DomainIntel,
    KnownDomain,
    PaymentIntel,
    WebsiteScan,
)
from app.models.governance import (  # noqa: E402, F401
    AuditLog,
    DraftNotice,
    EvidenceRecord,
    RiskAssessment,
    Verification,
    VerificationHistory,
)
