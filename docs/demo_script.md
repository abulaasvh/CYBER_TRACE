# CYBERTRACE 3-Minute Live Demo Script (`TN-2026-001`)

**Scenario:** `TN-2026-001` — Mixed Tamil/English NCRP complaint reporting an online investment scam at `https://invest-example.test` requesting UPI transfer to `sample@upi`.

## Pre-Demo Reset & Replay (CLI)
Run the automated end-to-end replay script (ensures mock-sites, scanner, and database are ready, runs all steps for `TN-2026-001`, exports CSV, and generates the draft Section 79(3)(b) PDF notice):
```powershell
cd backend
$env:DATABASE_URL="sqlite+aiosqlite:///./cybertrace_local.db"
$env:DATA_DIR="../data"
$env:EVIDENCE_DIR="../evidence_data"
$env:CONFIG_DIR="../config"
$env:SCANNER_URL="http://127.0.0.1:8001"
.\.venv\Scripts\python.exe ..\scripts\demo_run.py
```

## Live UI Walkthrough (3 Minutes)
1. **0:00 – 0:30 | Ingestion & Extraction (`/`, `/complaints/1`):**
   - Show the 200 seeded Tamil Nadu complaints across 8 districts.
   - Open `TN-2026-001` to show highlighted indicators (`invest-example.test`, `sample@upi`) extracted with regex + NLP + local LLM fallback label.
2. **0:30 – 1:00 | Correlation & Graph (`/graph`, `/campaigns`):**
   - Filter by `CAMP-01` or search `invest-example.test` / `sample@upi` to show why complaints are linked (with "possible relationship, requires verification").
3. **1:00 – 1:40 | Passive Website & Domain/Payment Intelligence (`/investigation`, `/intelligence`):**
   - Show the captured screenshot of `invest-example.test`, SHA-256 integrity check, `Simulated fixture data` badge, `sample@upi` payment red flags, and weighted payment risk score.
4. **1:40 – 2:20 | Risk Engine & Human Verification (`/risk`, `/verify`):**
   - Show the explainable risk breakdown and AI-recommended `Fake Investment` type.
   - Switch to `/verify`: demonstrate dismissing/confirming individual red flags, entering reviewer remarks, clicking **Confirm Classification** as `analyst`, then switching the top-bar role to `supervisor` and clicking **Approve for Notice**.
5. **2:20 – 3:00 | Evidence Vault, Timeline, Export & Draft Notice (`/reports`):**
   - Click **Verify Vault Integrity** to prove the SHA-256 hash chain is intact.
   - Show the vertical timeline distinguishing `Reported Time` vs `Captured Time`.
   - Export filtered CSV/XLSX and preview/download the **DRAFT - for officer review and legal vetting** Section 79(3)(b) notice PDF.
