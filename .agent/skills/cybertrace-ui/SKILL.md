---
name: cybertrace-ui
description: Build or change any CYBERTRACE frontend screen, component, layout, graph view or dashboard. Use for Next.js, Tailwind, Cytoscape.js and UI design work.
---
# Stack
Next.js (App Router) + TypeScript, Tailwind CSS, shadcn/ui components, Cytoscape.js for graphs, Recharts for small charts, TanStack Query for API calls.

# Design rules
- Light theme, white and slate surfaces, blue accent, restrained look suited to police analysts. Dense but readable tables.
- Risk colours only for meaning: Low green, Medium amber, High orange, Critical red. Always pair colour with a text label.
- Domain status badges: New, Previously Reported, Blacklisted, Under Monitoring, Actioned, Benign.
- Every AI output (type, score, link) shows "AI recommendation" with confidence and an expandable "Why" panel.
- Every page has loading, empty and error states. Keyboard accessible, labelled controls, AA contrast.

# Pages
1. Upload: CSV/XLSX dropzone, column preview, complaint table with row selection.
2. Complaint detail: narrative, extracted indicators with source and confidence.
3. Correlation graph: Cytoscape network, node-type filters, click a node or edge to see evidence and reasons.
4. Website investigation: screenshot, original and final URL, redirect chain, status, timestamp, SHA-256, detected login or payment elements, or the failure reason.
5. Domain and payment intelligence: registrar, dates, DNS, IP, hosting, SSL, blacklist status, payment modes and gateway.
6. Risk and verification: gauge, red flags with weights and reasons, AI type with confidence, Accept / Modify / Reject / Benign / Needs examination, remarks box.
7. Reports: consolidated records table, CSV/XLSX export, draft notice preview and PDF/DOCX download (enabled only after verification).
8. Admin: edit risk rules, weights, thresholds, categories, blacklist sources.

# Code rules
Typed API client generated from the backend OpenAPI schema, no hardcoded data in components, small reusable components, no secrets in the frontend.