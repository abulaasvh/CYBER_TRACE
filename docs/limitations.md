# CYBERTRACE Limitations & Honest Evaluation (`docs/limitations.md`)

This document tracks what is simulated versus real in the prototype and records honest clustering evaluation results (without over-tuning to synthetic fixtures).

## 1. Clustering Evaluation: Easy Mode vs. Hard Mode

Evaluated via `python -m scripts.evaluate_hard_mode` (application code never reads `ground_truth.json` or `hard_mode_ground_truth.json`):

| Metric | Easy Mode (200 complaints) | Hard Mode (100 complaints) |
|---|---:|---:|
| Ground-Truth Campaigns | 4 | 4 |
| Discovered Clusters | 4 | 6 |
| True Positive Pairs | 1765 | 437 |
| False Positive Pairs | 0 | 265 |
| False Negative Pairs | 0 | 75 |
| **Precision** | **1.0000** | **0.6225** |
| **Recall** | **1.0000** | **0.8535** |
| **F1 Score** | **1.0000** | **0.7199** |
| False Merges | 0 | 2 |

### Observed Weaknesses in Hard Mode (Not Over-Tuned)
1. **Single-indicator false merge on shared benign/unlisted domain (`CAMP-02`):** `hard_camp_c_loan` (12) and `hard_camp_d_rental` (12) merged into one cluster because both referenced `shared-info-portal.test`, which is not in `CORRELATION_STOPLIST`. Connected-components clustering treats any single non-stoplisted shared domain as a bridge.
2. **Decoy phone false merge (`CAMP-01`):** 5 unrelated courier decoy complaints sharing helpline `+919840090001` were merged into `hard_camp_a_rotating_invest` (20).
3. **Campaign split on wording-only rotation (`CAMP-03` & `CAMP-04`):** `hard_camp_b_rotating_job` split into a 15-complaint cluster and a 5-complaint cluster because the 5 Wave-2 complaints rotated domain, UPI handle, and dropped the phone number, sharing only narrative wording. The current correlation engine links only on shared normalized indicators and look-alike domains (not semantic narrative similarity).
4. **Spurious noise clusters (`CAMP-05`, `CAMP-06`):** 5 unrelated telecom decoys clustered on shared `info@common-help-desk.test`, and 2 noisy complaints formed a size-2 cluster.

## 2. Simulated vs. Real Components
- **Real / Functional:** CSV/XLSX ingestion & schema validation, regex + English spaCy extraction (with Ollama JSON retry & fallback), Levenshtein/homoglyph/TLD look-alike detection, NetworkX correlation clustering, isolated Playwright passive screenshot & DOM scanning, SSRF validation on every hop, SHA-256 evidence hashing & tamper detection, YAML-driven risk engine, rule-based classifier, audit logging.
- **Simulated / Local Offline:** 200+ synthetic NCRP complaints (no real citizen PII), 11 local `.test` fake scam/benign test sites served by `mock-sites`, `data/intel_fixtures.json` domain RDAP/DNS/SSL/history fixtures (always labeled `"Simulated fixture data"`), local blacklist/watchlist feeds (`allow_live_intel_lookup: false`, `allow_external_scan: false` by default).
- **Language Support:** Tamil and Tanglish mixed narratives are extracted via regex + optional local Ollama LLM; spaCy uses the English model (`en_core_web_sm`) strictly for English entity hints and false-positive cleanup—no Tamil NLP model is claimed.
