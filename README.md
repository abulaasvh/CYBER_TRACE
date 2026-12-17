# CYBERTRACE — Agentic AI-Powered Cyber Patrolling & Digital Intelligence Platform

**TN Police Hackathon 2026 | Team Traceforge**

CYBERTRACE is a local-first cybercrime investigation and digital intelligence prototype designed for Tamil Nadu Police cybercrime units. It ingests NCRP-style complaint exports (CSV/XLSX), extracts obfuscated cyber indicators, correlates hidden cross-district campaigns, passively inspects suspected websites in an isolated container, evaluates domain and payment red flags, computes explainable YAML-driven risk scores, mandates human verification, and generates tamper-evident evidence records and draft Section 79(3)(b) notices.

---

## Key Capabilities (Modules 1–8)

1. **Complaint Ingestion & Upload UI (`/complaints`):** Validates NCRP-style CSV/XLSX exports, previews schema columns, skips duplicate Complaint IDs, and manages the triage queue. Seeded with **200 synthetic complaints** across 8 Tamil Nadu districts (including mixed Tamil/English narratives and end-to-end demo scenario `TN-2026-001`).
2. **3-Layer Indicator Extraction (`/complaints/[id]`):** Extracts URLs, domains, emails, Indian phone numbers, UPI IDs, Telegram/WhatsApp/Instagram/Facebook handles, payment links, and crypto mentions using:
   - **Regex** with obfuscation normalization (`hxxp`, `[.]`, `(dot)`),
   - **English spaCy (`en_core_web_sm`)** cleanup and entity hints,
   - **Local Ollama LLM** strict-JSON extraction with automatic regex fallback when Ollama is offline.
3. **Campaign Correlation & Interactive Graph (`/graph`, `/campaigns`):** Builds an explainable **Cytoscape.js** network with **NetworkX** weighted clustering across shared payment IDs, domains, phones, handles, and Levenshtein/homoglyph look-alike matches against `config/protected_brands.yaml`.
4. **Passive Website Investigation (`/investigation`):** Runs Playwright Chromium inside an isolated container (`scanner_net` `internal: true`) against local `.test` mock sites (`mock-sites/`), capturing full-page screenshots, redirect chains, HTTP status, DOM login/payment indicators, and failure reasons with strict SSRF protection and SHA-256 hashing.
5. **Domain & Payment Intelligence (`/intelligence`):** Evaluates registrar/DNS/SSL/ASN fixtures (`data/intel_fixtures.json`, clearly labelled `Simulated fixture data`), blacklist status (`Confirmed Blacklisted`, `Reported`, `Suspected`, `Not Found`, `Unknown`), **16 weighted payment red flags** (`config/payment_red_flags.yaml`), and infrastructure correlation clusters.
6. **Explainable Risk Engine & Dual Classification (`/risk`, `/records`):** Evaluates configurable YAML rules (`config/risk_rules.yaml`) with per-flag weights, reasons, and evidence references; combines a deterministic rule-based classifier with an optional local Ollama second opinion (with fallback flag); and builds Section C consolidated records.
7. **Mandatory Human Verification (`/verify`):** Supports `analyst`, `supervisor`, and `admin` roles. Reviewers can confirm, modify, reject, flag for examination, or mark false positives, and dismiss individual red flags to recompute the verified risk score without overwriting AI recommendations.
8. **Tamper-Evident Evidence Vault, Timelines, Exports & Draft Notices (`/reports`):** Maintains a SHA-256 hash chain across stored artifacts, distinguishes `Reported Time` vs. `Captured Time` in timelines, exports filtered CSV and multi-sheet XLSX reports, and generates supervisor-gated **DRAFT** Section 79(3)(b) notices (PDF via ReportLab and DOCX via python-docx).

*(Planned future work: Module 9 Admin Rule Editor UI — see [docs/limitations.md](docs/limitations.md).)*

---

## Tech Stack

- **Frontend:** Next.js 14 (App Router), TypeScript, Tailwind CSS, shadcn/ui, Cytoscape.js, TanStack Query
- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL (or SQLite/aiosqlite for local dev), Pandas, spaCy, Ollama, NetworkX, RapidFuzz, ReportLab, python-docx, pytest
- **Scanner & Fixtures:** Isolated Playwright Chromium service + 11 static local `.test` mock sites (`mock-sites/`)
- **Infrastructure:** Docker Compose (fully local & offline-capable)

---

## Quick Start (Docker Compose)

1. Copy environment variables:
   ```bash
   cp .env.example .env
   ```
2. Start the platform (including offline mock test sites):
   ```bash
   docker compose --profile testsites up --build -d
   ```
   *(Optional local LLM)* Include Ollama:
   ```bash
   docker compose --profile testsites --profile llm up --build -d
   ```
3. Seed the synthetic demo dataset (200 complaints, 42 known domains, 4 campaigns, `TN-2026-001`):
   ```bash
   docker compose exec backend python -m scripts.seed
   ```
4. Open the application:
   - **Frontend:** `http://localhost:3000`
   - **Backend OpenAPI Docs:** `http://localhost:8000/docs`

---

## Run the Static Web Demo Locally Without Docker

CYBERTRACE includes a **Static Demo Mode** (`NEXT_PUBLIC_DEMO_MODE=true`) that runs 100% in the browser using recorded snapshots from `frontend/public/demo-data/`, with no backend, database, Docker, Ollama, or scanner service required:

```bash
cd frontend
npm install
npm run demo:build
npx serve out
```
Open `http://localhost:3000` and click **Start Guided Demo (8 Steps)** for a guided walkthrough of `TN-2026-001`, browser Web Crypto SHA-256 verification (with **Simulate Tampering**), live risk-flag recomputation, Analyst/Supervisor role gating, and sample CSV/XLSX/PDF downloads.

See [docs/DEMO_DEPLOY.md](docs/DEMO_DEPLOY.md) for deploying `frontend/out/` to **Vercel**, **Netlify**, or **GitHub Pages** (including `NEXT_PUBLIC_BASE_PATH`).

---

## End-to-End Demo Replay (`TN-2026-001`)

To replay the full `TN-2026-001` (`invest-example.test` / `sample@upi`) backend workflow from ingestion through draft PDF notice generation:

```powershell
cd backend
$env:DATABASE_URL="sqlite+aiosqlite:///./cybertrace_local.db"
$env:DATA_DIR="../data"
$env:EVIDENCE_DIR="../evidence_data"
$env:CONFIG_DIR="../config"
$env:SCANNER_URL="http://127.0.0.1:8001"
.\.venv\Scripts\python.exe ..\scripts\demo_run.py
```

See [docs/demo_script.md](docs/demo_script.md) for the 3-minute live walkthrough script.

---

## Running Tests & Verification

- **Backend pytest suite (123 tests):**
  ```bash
  docker compose exec backend pytest -v
  ```
  Or locally in `backend/.venv`:
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe -m pytest -v
  ```
- **Static Demo bundle & Playwright smoke test:**
  ```powershell
  backend\.venv\Scripts\python.exe scripts\verify_static_demo.py
  scanner\.venv\Scripts\python.exe scripts\smoke_static_demo.py
  ```

---

## Safety Guardrails & `allow_external_scan` Warning

> **WARNING:** `config/scan_allowlist.yaml` sets `allow_external_scan: false` by default.
> In demo/offline mode, only the allowlisted local `.test` sites hosted by `mock-sites` may be scanned, and `scanner_net` is marked `internal: true` with no outbound internet access.
> Do **not** set `allow_external_scan: true` unless you have explicit legal authorization, isolated egress controls, and understand that external scanning sends HTTP requests to live third-party servers. Private, loopback, link-local, and cloud-metadata IP ranges remain blocked by SSRF protections on every hop and redirect.

- **Passive analysis only:** No form submissions, credential entry, payments, or file downloads.
- **Isolated scanner:** Separate container with no host file mounts, no secrets, and no database access.
- **Human-in-the-loop:** AI outputs are recommendations only; human verification is mandatory before final classification or notice generation.
- **Synthetic data only:** All complaints, domains, and `.test` fixtures are synthetic; no real personal data or external AI services are used.

---

## Section 79(3)(b) Draft Notices — Legal Review Required

All notices generated by CYBERTRACE are stamped **"DRAFT - for officer review and legal vetting"** and use editable templates in `config/notice_templates/notices.yaml`. No statutory wording is hardcoded or invented by the platform. Before any operational use, the **Tamil Nadu Police Cyber Crime Wing Legal Section** must review and approve:
1. Official statutory citations and phrasing under Section 79(3)(b) of the IT Act, 2000 and applicable IT Rules.
2. Recipient intermediary designation, nodal officer address, and statutory compliance/preservation timelines.
3. Competent authority designation and official signature/dispatch block.
4. Category-specific justification templates and evidence-attachment standards.

---

## Additional Documentation

- [docs/decisions.md](docs/decisions.md) — Architectural & implementation decisions
- [docs/limitations.md](docs/limitations.md) — Simulated vs. real components and evaluation metrics
- [docs/demo_script.md](docs/demo_script.md) — 3-minute live demo walkthrough
- [docs/DEMO_DEPLOY.md](docs/DEMO_DEPLOY.md) — Static demo deployment guide (Vercel, Netlify, GitHub Pages)
