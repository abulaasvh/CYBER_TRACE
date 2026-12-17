---
name: cybertrace-guardrails
description: Safety, legal and evidence-integrity rules for CYBERTRACE. Always apply when scanning websites, handling payment data, scoring risk, storing evidence or generating notices.
---
- Passive analysis only: never submit forms, enter credentials, make payments or download files from scanned sites.
- Run the scanner in an isolated container with no access to the host network or files.
- AI output is a recommendation. Notices, blocking or classification can only be finalised after human verification.
- A blacklist match or a graph link is an investigative lead, never proof, and never labels a person as guilty.
- Use only synthetic complaint data and local test sites. No real victim data in the repository.
- Evidence is stored locally with SHA-256, timestamp and an audit log; verify hashes on read and flag mismatches.
- Every score and link must show reasons and evidence. Rules, weights, categories and sources must be configurable without code changes.
- Local deployment only: no complaint text sent to external AI services.