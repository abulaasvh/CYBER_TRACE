---
name: cybertrace-backend
description: Build or change CYBERTRACE backend logic: FastAPI endpoints, PostgreSQL models, indicator extraction, correlation, website scanning, domain intelligence, risk scoring, evidence and reports.
---
# Stack
Python 3.11, FastAPI, SQLAlchemy 2 + Alembic, PostgreSQL, Pandas + openpyxl, spaCy, Ollama (local LLM, JSON output), Playwright, dnspython, python-whois/RDAP via httpx, cryptography/ssl for certificates, hashlib SHA-256, ReportLab, python-docx, NetworkX for clustering, pytest, Docker Compose.

# Structure
backend/app/{api,services,models,schemas,config,workers}, config/risk_rules.yaml, config/fraud_categories.yaml, config/blacklist_sources.yaml, tests/.

# Services
- ingestion: parse CSV/XLSX, validate columns, store complaints.
- extraction: regex first (URLs, domains, emails, Indian phone numbers, UPI IDs, t.me, wa.me, Instagram, Facebook), then spaCy cleanup, then Ollama for context. Fall back to regex-only if Ollama is down. Store source and confidence.
- correlation: status labels, repeated indicators, look-alike detection (edit distance, homoglyphs, TLD swaps), shared infrastructure, campaign clustering with NetworkX. Each link stores reason and confidence.
- scanner: Playwright in an isolated container; record URL, final URL, redirects, status, timestamp, title, text, screenshot, SHA-256; record failures (timeout, DNS failure, CAPTCHA, geo-block, expired domain).
- domain_intel: RDAP/WHOIS, DNS, nameservers, MX, IP, ASN, hosting, SSL issuer and validity. All external lookups optional, cached, rate-limited.
- payments: detect payment modes and gateway from page content only, apply the payment red-flag rules.
- risk: weighted rules from YAML. Percentage = triggered weight / applicable weight x 100. Return flags, reasons, level.
- reports: consolidated record, CSV/XLSX export, PDF/DOCX draft notice from human-verified data only.

# API
POST /complaints/upload, GET /complaints, POST /analyze, GET /indicators, GET /graph, GET /campaigns, GET /scans/{id}, GET /risk/{id}, POST /verify/{id}, GET /export, POST /notice/{id}, GET/PUT /config/rules, GET /audit.

# Quality
Async endpoints, Pydantic schemas, audit_log on every action, pytest tests for extraction, scoring and look-alike detection, a seed script that generates synthetic data.