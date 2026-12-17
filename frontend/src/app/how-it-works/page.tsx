"use client";

import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Layers, Shield, Cpu, CheckCircle2, AlertCircle } from "lucide-react";
import { apiFetch } from "@/lib/api/client";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

const MODULES = [
  "1. Complaint Ingestion & Upload: Validates NCRP-style CSV/XLSX batches and stores normalized synthetic complaint records.",
  "2. Indicator Extraction: Three-layer pipeline (Regex + English spaCy cleanup + local Ollama LLM with automatic regex fallback) extracting URLs, domains, phones, UPI IDs, social handles, and crypto mentions.",
  "3. Campaign Correlation & Graph: Weighted NetworkX clustering and Cytoscape.js graph linking shared payment IDs, domains, and look-alike brands across districts.",
  "4. Passive Website Investigation: Isolated Playwright container capturing screenshots, redirect chains, and DOM login/payment signals with strict SSRF blocking.",
  "5. Domain & Payment Intelligence: Registrar/DNS/SSL enrichment, blacklist status mapping, and 16 weighted payment red flags.",
  "6. Explainable Risk Engine: Configurable YAML rules computing weighted red-flag percentages and dual rule + LLM website classification.",
  "7. Human Verification, Vault & Notices: Mandatory analyst review, supervisor approval gating, SHA-256 evidence hash chain, CSV/XLSX exports, and DRAFT Section 79(3)(b) notices.",
];

export default function HowItWorksPage() {
  const metaQuery = useQuery({
    queryKey: ["demo-meta"],
    queryFn: async () => {
      const r = await apiFetch("/demo-meta");
      if (!r.ok) return null;
      return r.json();
    },
  });

  const meta = metaQuery.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900">
          How CYBERTRACE Works — Architecture & Safety Design
        </h1>
        <p className="text-xs text-slate-600">
          End-to-end local intelligence pipeline from NCRP complaint ingestion to human-verified draft notices.
        </p>
      </div>

      {/* Static SVG Architecture Diagram */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-sm">
            <Layers className="h-4 w-4 text-blue-700" />
            <span>Platform Architecture (Fully Local Design)</span>
          </CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <svg
            viewBox="0 0 920 210"
            className="w-full min-w-[680px]"
            role="img"
            aria-label="CYBERTRACE Architecture Diagram"
          >
            <rect x="10" y="30" width="145" height="70" rx="8" fill="#eff6ff" stroke="#2563eb" strokeWidth="1.5" />
            <text x="82" y="58" textAnchor="middle" fontSize="12" fontWeight="700" fill="#1e3a8a">1. Next.js UI</text>
            <text x="82" y="76" textAnchor="middle" fontSize="10" fill="#475569">Analyst &amp; Supervisor</text>

            <line x1="155" y1="65" x2="195" y2="65" stroke="#64748b" strokeWidth="2" />
            <rect x="195" y="30" width="165" height="70" rx="8" fill="#f8fafc" stroke="#334155" strokeWidth="1.5" />
            <text x="277" y="58" textAnchor="middle" fontSize="12" fontWeight="700" fill="#0f172a">2. FastAPI Core</text>
            <text x="277" y="76" textAnchor="middle" fontSize="10" fill="#475569">Extract · Correlate · Risk</text>

            <line x1="360" y1="65" x2="400" y2="65" stroke="#64748b" strokeWidth="2" />
            <rect x="400" y="20" width="165" height="90" rx="8" fill="#fff7ed" stroke="#ea580c" strokeWidth="1.5" />
            <text x="482" y="48" textAnchor="middle" fontSize="12" fontWeight="700" fill="#9a3412">3. Isolated Scanner</text>
            <text x="482" y="66" textAnchor="middle" fontSize="10" fill="#7c2d12">Playwright + SSRF Guard</text>
            <text x="482" y="82" textAnchor="middle" fontSize="9" fill="#7c2d12">No host files · No downloads</text>

            <line x1="565" y1="65" x2="605" y2="65" stroke="#64748b" strokeWidth="2" />
            <rect x="605" y="30" width="145" height="70" rx="8" fill="#f0fdf4" stroke="#16a34a" strokeWidth="1.5" />
            <text x="677" y="58" textAnchor="middle" fontSize="12" fontWeight="700" fill="#14532d">4. Evidence Vault</text>
            <text x="677" y="76" textAnchor="middle" fontSize="10" fill="#166534">SHA-256 Hash Chain</text>

            <line x1="750" y1="65" x2="780" y2="65" stroke="#64748b" strokeWidth="2" />
            <rect x="780" y="30" width="130" height="70" rx="8" fill="#fef2f2" stroke="#dc2626" strokeWidth="1.5" />
            <text x="845" y="58" textAnchor="middle" fontSize="12" fontWeight="700" fill="#7f1d1d">5. Gated Notices</text>
            <text x="845" y="76" textAnchor="middle" fontSize="10" fill="#991b1b">DRAFT 79(3)(b)</text>

            <rect x="195" y="130" width="165" height="55" rx="8" fill="#f1f5f9" stroke="#64748b" strokeWidth="1.2" />
            <text x="277" y="155" textAnchor="middle" fontSize="11" fontWeight="700" fill="#0f172a">PostgreSQL + YAML</text>
            <text x="277" y="171" textAnchor="middle" fontSize="9" fill="#475569">Configurable Rules &amp; Audit</text>

            <rect x="400" y="130" width="165" height="55" rx="8" fill="#f1f5f9" stroke="#64748b" strokeWidth="1.2" />
            <text x="482" y="155" textAnchor="middle" fontSize="11" fontWeight="700" fill="#0f172a">spaCy + Local Ollama</text>
            <text x="482" y="171" textAnchor="middle" fontSize="9" fill="#475569">Offline NLP + Fallback</text>

            <line x1="277" y1="100" x2="277" y2="130" stroke="#64748b" strokeWidth="1.5" />
            <line x1="482" y1="100" x2="482" y2="130" stroke="#64748b" strokeWidth="1.5" />
          </svg>
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Cpu className="h-4 w-4 text-blue-700" />
              <span>7 Workflow Modules</span>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs text-slate-700">
            {MODULES.map((m) => (
              <p key={m} className="rounded border border-slate-100 bg-slate-50 px-3 py-2">
                {m}
              </p>
            ))}
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <Shield className="h-4 w-4 text-emerald-700" />
                <span>Safety & Legal Guardrails</span>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-1.5 text-xs text-slate-700">
              <p>• <strong>Isolated Scanner:</strong> Separate container with no host filesystem mounts or database access.</p>
              <p>• <strong>SSRF Protection:</strong> Private, loopback, link-local, and metadata IPs blocked on every hop and redirect.</p>
              <p>• <strong>Passive Only:</strong> Never submits forms, enters credentials, triggers payments, or downloads files.</p>
              <p>• <strong>Mandatory Verification:</strong> AI scores are decision support; supervisor approval gates all notices.</p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <CheckCircle2 className="h-4 w-4 text-blue-700" />
                <span>Prototype Status (Honest Disclosure)</span>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs text-slate-700">
              <p>
                <strong>Implemented in full platform:</strong> Next.js App Router + TypeScript + Cytoscape.js, FastAPI + SQLAlchemy + Alembic, spaCy + Ollama fallback, Playwright isolated scanner, ReportLab/python-docx notices, 123 passing pytest cases.
              </p>
              <p>
                <strong>Simulated in this static web demo:</strong> Actions replay recorded snapshots from our local prototype run (`{meta?.counts?.complaints ?? 200}` complaints, `{meta?.counts?.scans ?? 11}` local `.test` site scans, simulated RDAP/DNS fixtures).
              </p>
              {meta ? (
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <Badge variant="outline">
                    Extraction layers: {(meta.extraction_layers_used || []).join(" + ")}
                  </Badge>
                  <Badge variant="outline">
                    Classifier: {meta.classifier_llm_used ? "Ollama LLM + Rules" : "Rule-based fallback (LLM offline)"}
                  </Badge>
                </div>
              ) : null}
              <p className="flex items-start gap-1.5 text-slate-600 pt-1">
                <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-600" />
                <span>
                  <strong>Future work:</strong> Module 9 Admin YAML Rule Editor UI, live authorised CERT-In/I4C feed adapters, and Cyber Crime Wing legal vetting of Section 79(3)(b) statutory text.
                </span>
              </p>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
