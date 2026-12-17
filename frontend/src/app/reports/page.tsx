"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Clock,
  Download,
  FileText,
  Lock,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import {
  apiFetch,
  getApiClient,
  getExportUrl,
  getNoticeFileUrl,
  type VerificationQueueItem,
} from "@/lib/api/client";
import { useActor } from "@/lib/actor";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

interface EvidenceItem {
  id: number;
  complaint_id: number | null;
  scan_id: number | null;
  artifact_type: string;
  file_path: string;
  sha256: string;
  prev_hash: string | null;
  chain_hash: string | null;
  source_ref: string | null;
  created_at: string;
}

interface NoticeItem {
  id: number;
  assessment_id: number;
  domain: string | null;
  verified_category: string;
  intermediary: string;
  format: string;
  file_sha256: string;
  evidence_sha256: string | null;
  confirmed_flags_json: Array<{ id: string; description: string; reason: string }> | null;
  generated_by: string;
  created_at: string;
}

interface TimelineEvent {
  event: string;
  time_label: string;
  timestamp: string;
  detail: string;
  source: string;
}

export default function ReportsAndEvidencePage() {
  const { actorName, actorRole } = useActor();
  const qc = useQueryClient();

  const [districtFilter, setDistrictFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [verFilter, setVerFilter] = useState("");
  const [selectedScanId, setSelectedScanId] = useState<number | null>(null);
  const [intermediary, setIntermediary] = useState(
    "Example Domain Registrar & Hosting Pvt Ltd (Placeholder)"
  );
  const [selectedAssessId, setSelectedAssessId] = useState<number | null>(null);
  const [previewNotice, setPreviewNotice] = useState<NoticeItem | null>(null);
  const [noticeErr, setNoticeErr] = useState<string | null>(null);

  const evidenceQuery = useQuery({
    queryKey: ["evidence-list"],
    queryFn: async () => {
      const r = await apiFetch(`/evidence`);
      if (!r.ok) throw new Error("Failed to load evidence");
      return (await r.json()) as EvidenceItem[];
    },
  });

  const noticesQuery = useQuery({
    queryKey: ["notices-list"],
    queryFn: async () => {
      const r = await apiFetch(`/notices`);
      if (!r.ok) throw new Error("Failed to load notices");
      return (await r.json()) as NoticeItem[];
    },
  });

  const queueQuery = useQuery({
    queryKey: ["approved-for-notice"],
    staleTime: 0,
    queryFn: async () => {
      const client = getApiClient({ name: actorName, role: actorRole });
      const { data } = await client.GET("/queue");
      return (data ?? []) as VerificationQueueItem[];
    },
  });

  const vaultMutation = useMutation({
    mutationFn: async () => {
      const r = await apiFetch(`/evidence/verify-vault`, {
        method: "POST",
        headers: { "X-Actor-Name": actorName, "X-Actor-Role": actorRole },
      });
      return r.json();
    },
  });

  const activeScanId =
    selectedScanId ??
    evidenceQuery.data?.find((e) => e.scan_id !== null)?.scan_id ??
    null;

  const timelineQuery = useQuery({
    queryKey: ["website-timeline", activeScanId],
    enabled: activeScanId !== null,
    queryFn: async () => {
      const r = await apiFetch(`/timeline/${activeScanId}`);
      if (!r.ok) throw new Error("Failed to load timeline");
      return (await r.json()) as {
        website_id: number;
        domain: string;
        events: TimelineEvent[];
      };
    },
  });

  const generateNoticeMutation = useMutation({
    mutationFn: async (vars: { assessmentId: number; fmt: "pdf" | "docx" }) => {
      setNoticeErr(null);
      const r = await apiFetch(`/notice/${vars.assessmentId}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Actor-Name": actorName,
          "X-Actor-Role": actorRole,
        },
        body: JSON.stringify({ intermediary, format: vars.fmt }),
      });
      const body = await r.json();
      if (!r.ok) throw new Error(body?.detail || "Notice generation failed");
      return body as NoticeItem;
    },
    onSuccess: (n) => {
      qc.invalidateQueries({ queryKey: ["notices-list"] });
      qc.invalidateQueries({ queryKey: ["evidence-list"] });
      setPreviewNotice(n);
    },
    onError: (err: Error) => setNoticeErr(err.message),
  });

  const approvedItems = (queueQuery.data ?? []).filter(
    (q) =>
      q.supervisor_approved &&
      (q.verification_status === "Confirmed" || q.verification_status === "Modified")
  );
  const effectiveAssessId =
    selectedAssessId ?? approvedItems[0]?.assessment_id ?? null;

  const exportUrl = (fmt: "csv" | "xlsx") => {
    const params = new URLSearchParams({ format: fmt });
    if (districtFilter) params.set("district", districtFilter);
    if (riskFilter) params.set("risk_level", riskFilter);
    if (verFilter) params.set("verification_status", verFilter);
    return getExportUrl(fmt, params);
  };

  return (
    <div className="space-y-5">
      {/* Exports & Draft Notices */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Download className="h-4 w-4 text-blue-700" />
              Consolidated Section C Exports (CSV / XLSX)
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="grid grid-cols-3 gap-2">
              <input
                placeholder="District..."
                value={districtFilter}
                onChange={(e) => setDistrictFilter(e.target.value)}
                className="h-8 rounded border border-slate-300 px-2"
              />
              <select
                value={riskFilter}
                onChange={(e) => setRiskFilter(e.target.value)}
                className="h-8 rounded border border-slate-300 bg-white px-2"
              >
                <option value="">All Risk Levels</option>
                <option value="Critical">Critical</option>
                <option value="High">High</option>
                <option value="Medium">Medium</option>
                <option value="Low">Low</option>
              </select>
              <select
                value={verFilter}
                onChange={(e) => setVerFilter(e.target.value)}
                className="h-8 rounded border border-slate-300 bg-white px-2"
              >
                <option value="">All Verifications</option>
                <option value="Pending">Pending</option>
                <option value="Confirmed">Confirmed</option>
                <option value="Modified">Modified</option>
              </select>
            </div>
            <div className="flex gap-2">
              <a
                href={exportUrl("csv")}
                download="cybertrace_consolidated_records.csv"
                className="inline-flex items-center gap-1.5 rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
              >
                <Download className="h-3.5 w-3.5" />
                Download CSV
              </a>
              <a
                href={exportUrl("xlsx")}
                download="cybertrace_consolidated_records.xlsx"
                className="inline-flex items-center gap-1.5 rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50"
              >
                <Download className="h-3.5 w-3.5" />
                Download XLSX (with Red Flags Sheet)
              </a>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <FileText className="h-4 w-4 text-rose-700" />
              Draft Section 79(3)(b) Notices (Supervisor Gated)
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <p className="rounded border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900">
              All generated notices are stamped{" "}
              <strong>DRAFT - for officer review and legal vetting</strong> and
              embed only human-verified categories & confirmed red flags.
            </p>
            <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
              <select
                value={effectiveAssessId ?? ""}
                onChange={(e) =>
                  setSelectedAssessId(e.target.value ? Number(e.target.value) : null)
                }
                className="h-8 rounded border border-slate-300 bg-white px-2"
              >
                {approvedItems.length === 0 ? (
                  <option value="">No supervisor-approved items yet</option>
                ) : (
                  approvedItems.map((it) => (
                    <option key={it.assessment_id} value={it.assessment_id}>
                      #{it.assessment_id} — {it.domain} ({it.final_category})
                    </option>
                  ))
                )}
              </select>
              <input
                value={intermediary}
                onChange={(e) => setIntermediary(e.target.value)}
                placeholder="Recipient Intermediary..."
                className="h-8 rounded border border-slate-300 px-2"
              />
            </div>
            {noticeErr && (
              <p className="text-xs font-medium text-rose-700">{noticeErr}</p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                disabled={
                  !effectiveAssessId ||
                  generateNoticeMutation.isPending ||
                  (actorRole !== "supervisor" && actorRole !== "admin")
                }
                onClick={() =>
                  effectiveAssessId &&
                  generateNoticeMutation.mutate({
                    assessmentId: effectiveAssessId,
                    fmt: "pdf",
                  })
                }
                className="bg-blue-700 hover:bg-blue-800 text-white"
              >
                Generate Draft PDF
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={
                  !effectiveAssessId ||
                  generateNoticeMutation.isPending ||
                  (actorRole !== "supervisor" && actorRole !== "admin")
                }
                onClick={() =>
                  effectiveAssessId &&
                  generateNoticeMutation.mutate({
                    assessmentId: effectiveAssessId,
                    fmt: "docx",
                  })
                }
              >
                Generate Draft DOCX
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Notice Preview Modal */}
      {previewNotice && (
        <Card className="border-blue-400 bg-blue-50/40">
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm text-blue-900">
                Draft Notice Preview — #{previewNotice.id} ({previewNotice.domain})
              </CardTitle>
              <Button
                size="sm"
                variant="outline"
                onClick={() => setPreviewNotice(null)}
              >
                Close Preview
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            <p className="font-semibold text-rose-800">
              Banner: DRAFT - for officer review and legal vetting
            </p>
            <p>
              <strong>Verified Category:</strong> {previewNotice.verified_category} |{" "}
              <strong>Intermediary:</strong> {previewNotice.intermediary}
            </p>
            <p className="font-mono text-[11px]">
              File SHA-256: {previewNotice.file_sha256}
            </p>
            <p className="font-mono text-[11px]">
              Evidence SHA-256: {previewNotice.evidence_sha256 || "N/A"}
            </p>
            <div>
              <strong>Confirmed Red Flags:</strong>{" "}
              {(previewNotice.confirmed_flags_json ?? []).length}
            </div>
            <a
              href={getNoticeFileUrl(previewNotice.id, previewNotice.format)}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded bg-blue-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-800"
            >
              <Download className="h-3.5 w-3.5" />
              Download {previewNotice.format.toUpperCase()}
            </a>
          </CardContent>
        </Card>
      )}

      {/* Generated Notices Table */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">
            Generated Draft Notices ({noticesQuery.data?.length ?? 0})
          </CardTitle>
        </CardHeader>
        <CardContent className="text-xs">
          {(noticesQuery.data ?? []).length === 0 ? (
            <p className="text-slate-500">No draft notices generated yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] text-slate-500">
                    <th className="py-1.5 pr-3">ID</th>
                    <th className="py-1.5 pr-3">Domain</th>
                    <th className="py-1.5 pr-3">Verified Category</th>
                    <th className="py-1.5 pr-3">Officer</th>
                    <th className="py-1.5 pr-3">File SHA-256</th>
                    <th className="py-1.5">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {(noticesQuery.data ?? []).map((n) => (
                    <tr key={n.id} className="border-b border-slate-100">
                      <td className="py-1.5 pr-3">#{n.id}</td>
                      <td className="py-1.5 pr-3 font-medium">{n.domain}</td>
                      <td className="py-1.5 pr-3">{n.verified_category}</td>
                      <td className="py-1.5 pr-3">{n.generated_by}</td>
                      <td className="py-1.5 pr-3 font-mono text-[11px]">
                        {n.file_sha256.slice(0, 16)}...
                      </td>
                      <td className="py-1.5">
                        <button
                          type="button"
                          onClick={() => setPreviewNotice(n)}
                          className="text-blue-700 underline hover:text-blue-900"
                        >
                          Preview / Download
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Evidence Vault + Timeline */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <Lock className="h-4 w-4 text-slate-700" />
                Evidence Vault ({evidenceQuery.data?.length ?? 0} records)
              </CardTitle>
              <Button
                size="sm"
                variant="outline"
                onClick={() => vaultMutation.mutate()}
                disabled={vaultMutation.isPending}
              >
                Verify Vault Integrity
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {vaultMutation.data && (
              <div
                className={`flex items-start gap-2 rounded border p-2.5 ${
                  vaultMutation.data.valid
                    ? "border-emerald-300 bg-emerald-50 text-emerald-900"
                    : "border-rose-300 bg-rose-50 text-rose-900"
                }`}
              >
                {vaultMutation.data.valid ? (
                  <ShieldCheck className="h-4 w-4 shrink-0" />
                ) : (
                  <ShieldAlert className="h-4 w-4 shrink-0" />
                )}
                <div>
                  <p className="font-semibold">
                    {vaultMutation.data.valid
                      ? `Vault Hash Chain Verified (${vaultMutation.data.checked_records} records intact)`
                      : `Tamper Detected at Evidence #${vaultMutation.data.first_broken_link?.evidence_id}`}
                  </p>
                  {vaultMutation.data.first_broken_link && (
                    <p>{vaultMutation.data.first_broken_link.detail}</p>
                  )}
                </div>
              </div>
            )}

            <div className="max-h-72 space-y-1.5 overflow-y-auto">
              {(evidenceQuery.data ?? []).slice(0, 30).map((ev) => (
                <div
                  key={ev.id}
                  onClick={() => ev.scan_id && setSelectedScanId(ev.scan_id)}
                  className="cursor-pointer rounded border border-slate-200 p-2 hover:bg-slate-50"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold">
                      #{ev.id} · {ev.artifact_type}
                    </span>
                    <span className="text-[11px] text-slate-500">
                      {ev.source_ref || "N/A"}
                    </span>
                  </div>
                  <p className="mt-0.5 font-mono text-[10px] text-slate-600">
                    SHA-256: {ev.sha256.slice(0, 24)}... | Chain:{" "}
                    {(ev.chain_hash || "none").slice(0, 16)}...
                  </p>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Clock className="h-4 w-4 text-slate-700" />
              Investigation Timeline (Scan #{activeScanId ?? "—"})
            </CardTitle>
          </CardHeader>
          <CardContent className="max-h-96 space-y-2.5 overflow-y-auto text-xs">
            {!timelineQuery.data ? (
              <p className="text-slate-500">
                Select an evidence record with a scan ID to inspect its timeline.
              </p>
            ) : (
              timelineQuery.data.events.map((ev, idx) => (
                <div
                  key={`${ev.event}-${idx}`}
                  className="relative border-l-2 border-slate-300 pl-3 pb-2"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-slate-900">{ev.event}</span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                        ev.time_label === "Reported Time"
                          ? "bg-amber-100 text-amber-800"
                          : "bg-blue-100 text-blue-800"
                      }`}
                    >
                      {ev.time_label}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-500">
                    {new Date(ev.timestamp).toLocaleString()} · {ev.source}
                  </p>
                  <p className="text-slate-700">{ev.detail}</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
