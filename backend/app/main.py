"""FastAPI entrypoint for the CYBERTRACE platform."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.complaints import router as complaints_router
from app.api.correlation import router as correlation_router
from app.api.evidence_reports import router as evidence_reports_router
from app.api.extraction import router as extraction_router
from app.api.intelligence import router as intelligence_router
from app.api.risk import router as risk_router
from app.api.scans import router as scans_router
from app.api.verification import router as verification_router
from app.core.config import settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.evidence_path.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Agentic AI-Powered Cyber Patrolling and Digital Intelligence Platform (TN Police Hackathon 2026)",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["System"])
async def health_check() -> dict[str, str | bool]:
    """Readiness check endpoint."""
    return {
        "status": "ok",
        "service": "cybertrace-backend",
        "offline_mode": settings.offline_mode,
    }


app.include_router(complaints_router)
app.include_router(extraction_router)
app.include_router(correlation_router)
app.include_router(scans_router)
app.include_router(intelligence_router)
app.include_router(risk_router)
app.include_router(verification_router)
app.include_router(evidence_reports_router)
