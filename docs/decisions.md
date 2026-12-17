# Architectural & Design Decisions (`docs/decisions.md`)

This document records simple, pragmatic choices made for ambiguous requirements during the CYBERTRACE prototype build.

## 1. Local Fake Scam Test Sites (5 Sites / 6 Behaviors)
- **Context:** The specification asks to *"Build 5 local fake scam test sites (fake investment, fake job, look-alike bank login, fake shop, one that returns a CAPTCHA and one that times out)"*, which describes 6 distinct HTTP/browser behaviors.
- **Decision:** Serve all 6 `.test` hostnames from a single lightweight `mock-sites` FastAPI service on the isolated `scanner_net` Docker network using Host-header routing and Docker network aliases (`invest-example.test`, `tn-govt-jobs-portal.test`, `icici-verify-secure.test`, `chennai-megadeals.test`, `verify-human-gate.test`, `timeout-gateway.test`). This covers 100% of requested behaviors with minimal container overhead.

## 2. Offline Domain Intelligence & Blacklists
- **Context:** `.test` domains are IANA-reserved and do not resolve on public DNS or RDAP.
- **Decision:** Default `OFFLINE_MODE=true`. The `domain_intel` service provides deterministic local registry/DNS/NS/MX/IP/SSL fixtures for `.test` domains and evaluates matches against `config/blacklist_sources.yaml`. When `OFFLINE_MODE=false`, external RDAP/DNS/SSL lookups are cached and rate-limited.

## 3. Local LLM (Ollama) Profile & Fallback
- **Context:** Running an LLM container continuously requires significant RAM/VRAM on demo laptops.
- **Decision:** Include `ollama` in `docker-compose.yml` under an optional profile (`--profile llm`). The backend extractor automatically uses Ollama when reachable at `OLLAMA_BASE_URL` and transparently falls back to regex + spaCy extraction (`fallback_used=true`) when offline.

## 4. Database Portability & Async Driver
- **Context:** Production/Compose uses PostgreSQL 16 (`asyncpg`), while fast local unit tests benefit from an in-memory/temp async database.
- **Decision:** Use SQLAlchemy 2 async ORM with portable `JSON` and standard SQL types (avoiding dialect-locked column types where unnecessary) so `pytest` runs cleanly against `sqlite+aiosqlite` while Docker Compose runs against PostgreSQL 16 via Alembic migrations.

## 5. Prototype Role Toggle (Analyst / Admin)
- **Context:** Verification and Admin config editing require clear audit attribution without storing real personal user accounts.
- **Decision:** Use a lightweight local role/actor selector header (`X-Actor-Name`, `X-Actor-Role`: `analyst` | `admin`) with no external authentication or real PII, allowing reviewers to test mandatory human verification and YAML rule editing immediately after `docker compose up`.

## 6. NCRP CSV/XLSX Column Normalization
- **Context:** NCRP exports sometimes vary slightly in header casing or spacing (e.g., `Complaint ID` vs `complaint_id`, `Crime Additional Information` vs `crime_additional_info`).
- **Decision:** Normalize headers case-insensitively with canonical aliases in `ingestion.py`, requiring at minimum `Complaint ID` (or generated ref fallback if explicitly mapped) and `Crime Additional Information`, while preserving optional fields (`District`, `Category`, `Sub Category`, `Amount Lost`, `Incident Date`, `Complainant Alias`).

## 7. API Route Naming
- **Context:** `cybertrace-backend` specifies clean endpoint paths (`/complaints/upload`, `/complaints`, `/analyze`, `/indicators`, `/graph`, `/campaigns`, `/scans/{id}`, `/risk/{id}`, `/verify/{id}`, `/export`, `/notice/{id}`, `/config/rules`, `/audit`).
- **Decision:** Expose these exact routes directly on the FastAPI app (with `/health` and OpenAPI `/openapi.json`) so frontend OpenAPI client generation and skill documentation match 1:1.
