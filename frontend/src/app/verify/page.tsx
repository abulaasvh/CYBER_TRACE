"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  History,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import {
  apiFetch,
  getApiClient,
  getScreenshotUrl,
  type RiskAssessmentOut,
  type VerificationHistoryItem,
  type VerificationQueueItem,
  type VerificationStateOut,
} from "@/lib/api/client";
import { useActor } from "@/lib/actor";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const CATEGORIES = [
  "Fake Investment",
  "Fake Bank",
  "Phishing",
  "Fake Job",
  "Fake Shopping",
  "Crypto Scam",
  "Fake Government",
  "Impersonation",
  "Fake Customer Care",
  "Other Cyber-Fraud",
  "Suspicious / Undetermined",
  "Benign",
];

function statusTone(status: string) {
  switch (status) {
    case "Confirmed":
      return "bg-emerald-100 text-emerald-800 border-emerald-300";
    case "Modified":
      return "bg-blue-100 text-blue-800 border-blue-300";
    case "Rejected":
    case "False Positive":
      return "bg-slate-200 text-slate-800 border-slate-300";
    case "Needs Examination":
      return "bg-amber-100 text-amber-800 border-amber-300";
    default:
      return "bg-rose-100 text-rose-800 border-rose-300";
  }
}

export default function HumanVerificationPage() {
  const { actorName, actorRole } = useActor();
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [districtFilter, setDistrictFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [remarks, setRemarks] = useState("");
  const [modifiedCategory, setModifiedCategory] = useState("Fake Investment");
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);

  const queueQuery = useQuery({
    queryKey: ["verify-queue", statusFilter, districtFilter, typeFilter],
    queryFn: async () => {
      const client = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await client.GET("/queue", {
        params: {
          query: {
            status: statusFilter || undefined,
            district: districtFilter || undefined,
            website_type: typeFilter || undefined,
          },
        },
      });
      if (error) throw new Error("Failed to load verification queue");
      return (data ?? []) as VerificationQueueItem[];
    },
  });

  const activeId = selectedId ?? queueQuery.data?.[0]?.assessment_id ?? null;

  const assessmentQuery = useQuery({
    queryKey: ["assessment-detail", activeId],
    enabled: activeId !== null,
    queryFn: async () => {
      const client = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await client.GET("/assessments/{assessment_id}", {
        params: { path: { assessment_id: activeId! } },
      });
      if (error) throw new Error("Failed to load assessment");
      return data as RiskAssessmentOut;
    },
  });

  const verStateQuery = useQuery({
    queryKey: ["verify-state", activeId],
    enabled: activeId !== null,
    queryFn: async () => {
      const client = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await client.GET("/verify/{assessment_id}", {
        params: { path: { assessment_id: activeId! } },
      });
      if (error) throw new Error("Failed to load verification state");
      return data as VerificationStateOut;
    },
  });

  const historyQuery = useQuery({
    queryKey: ["verify-history", activeId],
    enabled: activeId !== null,
    queryFn: async () => {
      const client = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await client.GET("/verifications/{assessment_id}/history", {
        params: { path: { assessment_id: activeId! } },
      });
      if (error) throw new Error("Failed to load verification history");
      return (data ?? []) as VerificationHistoryItem[];
    },
  });

  const refreshAll = () => {
    qc.invalidateQueries({ queryKey: ["verify-queue"] });
    qc.invalidateQueries({ queryKey: ["approved-for-notice"] });
    qc.invalidateQueries({ queryKey: ["verify-state", activeId] });
    qc.invalidateQueries({ queryKey: ["verify-history", activeId] });
    qc.invalidateQueries({ queryKey: ["assessment-detail", activeId] });
  };

  const decisionMutation = useMutation({
    mutationFn: async (vars: {
      decision:
        | "Confirmed"
        | "Rejected"
        | "Modified"
        | "Needs Examination"
        | "False Positive"
        | "ApproveNotice";
      final_category?: string;
    }) => {
      setActionErr(null);
      setActionMsg(null);
      const resp = await apiFetch(`/verify/${activeId}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Actor-Name": actorName,
          "X-Actor-Role": actorRole,
        },
        body: JSON.stringify({
          decision: vars.decision,
          final_category: vars.final_category,
          remarks,
        }),
      });
      const body = await resp.json();
      if (!resp.ok) {
        throw new Error(body?.detail || "Verification action failed");
      }
      return body as VerificationStateOut;
    },
    onSuccess: (res) => {
      setActionMsg(
        `Saved: ${res.decision}${res.supervisor_approved ? " (Supervisor Approved)" : ""}`
      );
      refreshAll();
    },
    onError: (err: Error) => {
      setActionErr(err.message);
    },
  });

  const toggleFlagMutation = useMutation({
    mutationFn: async (vars: { confirmed: string[]; dismissed: string[] }) => {
      setActionErr(null);
      const resp = await apiFetch(`/verify/${activeId}/flags`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Actor-Name": actorName,
          "X-Actor-Role": actorRole,
        },
        body: JSON.stringify({
          confirmed_flag_ids: vars.confirmed,
          dismissed_flag_ids: vars.dismissed,
          remarks,
        }),
      });
      const body = await resp.json();
      if (!resp.ok) throw new Error(body?.detail || "Flag update failed");
      return body as VerificationStateOut;
    },
    onSuccess: () => {
      setActionMsg("Updated per-flag confirmation and recomputed verified risk score.");
      refreshAll();
    },
    onError: (err: Error) => setActionErr(err.message),
  });

  const assess = assessmentQuery.data;
  const ver = verStateQuery.data;
  const triggeredRules = (assess?.rules ?? []).filter((r) => r.triggered);
  const dismissedSet = new Set(ver?.dismissed_flag_ids ?? []);

  const handleToggleFlag = (ruleId: string) => {
    const nextDismissed = new Set(dismissedSet);
    if (nextDismissed.has(ruleId)) {
      nextDismissed.delete(ruleId);
    } else {
      nextDismissed.add(ruleId);
    }
    const nextConfirmed = triggeredRules
      .map((r) => r.id)
      .filter((id) => !nextDismissed.has(id));
    toggleFlagMutation.mutate({
      confirmed: nextConfirmed,
      dismissed: Array.from(nextDismissed),
    });
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-4 py-2.5 text-xs font-medium text-amber-900">
        <AlertTriangle className="h-4 w-4 shrink-0 text-amber-700" />
        <span>
          AI output is decision support. Human verification is mandatory before final
          classification or Section 79(3)(b) notice generation.
        </span>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[360px_1fr]">
        {/* Left: Verification Queue */}
        <Card className="h-fit">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm font-semibold">
              Verification Queue ({queueQuery.data?.length ?? 0})
            </CardTitle>
            <div className="mt-2 grid grid-cols-1 gap-2 text-xs">
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="h-8 rounded border border-slate-300 bg-white px-2"
              >
                <option value="">All Statuses</option>
                <option value="Pending">Pending</option>
                <option value="Confirmed">Confirmed</option>
                <option value="Modified">Modified</option>
                <option value="Needs Examination">Needs Examination</option>
                <option value="Rejected">Rejected</option>
                <option value="False Positive">False Positive</option>
              </select>
              <div className="grid grid-cols-2 gap-2">
                <input
                  placeholder="District filter..."
                  value={districtFilter}
                  onChange={(e) => setDistrictFilter(e.target.value)}
                  className="h-8 rounded border border-slate-300 px-2"
                />
                <input
                  placeholder="Type filter..."
                  value={typeFilter}
                  onChange={(e) => setTypeFilter(e.target.value)}
                  className="h-8 rounded border border-slate-300 px-2"
                />
              </div>
            </div>
          </CardHeader>
          <CardContent className="max-h-[680px] space-y-2 overflow-y-auto pt-0">
            {queueQuery.isLoading && (
              <p className="text-xs text-slate-500">Loading queue...</p>
            )}
            {queueQuery.isError && (
              <p className="text-xs text-rose-600">Failed to load queue.</p>
            )}
            {!queueQuery.isLoading && (queueQuery.data?.length ?? 0) === 0 && (
              <p className="text-xs text-slate-500">
                No risk assessments in queue. Run a scan & assessment first.
              </p>
            )}
            {(queueQuery.data ?? []).map((item) => {
              const selected = item.assessment_id === activeId;
              return (
                <button
                  key={item.assessment_id}
                  type="button"
                  onClick={() => {
                    setSelectedId(item.assessment_id);
                    setActionMsg(null);
                    setActionErr(null);
                  }}
                  className={`w-full rounded-md border p-2.5 text-left text-xs transition ${
                    selected
                      ? "border-blue-500 bg-blue-50"
                      : "border-slate-200 bg-white hover:bg-slate-50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900 truncate">
                      {item.domain || `Assessment #${item.assessment_id}`}
                    </span>
                    <span className="font-mono text-[11px] font-bold text-slate-800">
                      {item.ai_risk_percentage}%
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5">
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${statusTone(
                        item.verification_status
                      )}`}
                    >
                      {item.verification_status}
                    </span>
                    <span className="text-[11px] text-slate-600">
                      {item.ai_website_type}
                    </span>
                    {item.supervisor_approved && (
                      <Badge className="bg-emerald-700 text-white text-[10px]">
                        Sup. Approved
                      </Badge>
                    )}
                  </div>
                </button>
              );
            })}
          </CardContent>
        </Card>

        {/* Right: Review Screen */}
        <div className="space-y-4">
          {!activeId || !assess ? (
            <Card>
              <CardContent className="py-12 text-center text-xs text-slate-500">
                Select an assessment from the verification queue to review evidence,
                confirm or dismiss red flags, and record your decision.
              </CardContent>
            </Card>
          ) : (
            <>
              <Card>
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <CardTitle className="text-base">
                        Review: {assess.domain || `Assessment #${assess.id}`}
                      </CardTitle>
                      <p className="text-xs text-slate-500">
                        {assess.url} | Assessment #{assess.id} | Scan #{assess.scan_id ?? "N/A"}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`rounded border px-2 py-1 text-xs font-semibold ${statusTone(
                          ver?.decision ?? assess.verification_status
                        )}`}
                      >
                        {ver?.decision ?? assess.verification_status}
                      </span>
                      {ver?.supervisor_approved && (
                        <span className="inline-flex items-center gap-1 rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-800">
                          <ShieldCheck className="h-3.5 w-3.5" />
                          Supervisor Approved
                        </span>
                      )}
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  {/* AI vs Verified side-by-side */}
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                    <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs">
                      <p className="font-semibold text-slate-700">
                        AI Recommendation (Read-Only)
                      </p>
                      <p className="mt-1 text-slate-900">
                        Type: <strong>{assess.ai_website_type}</strong> (
                        {Math.round(assess.ai_confidence * 100)}% confidence)
                      </p>
                      <p className="text-slate-900">
                        AI Score: <strong>{assess.red_flag_percentage}%</strong> (
                        {assess.risk_level})
                      </p>
                      <p className="text-slate-600">
                        Suggested Action: {assess.recommended_action}
                      </p>
                    </div>

                    <div className="rounded-md border border-blue-200 bg-blue-50/50 p-3 text-xs">
                      <p className="font-semibold text-blue-900">
                        Human-Verified Output
                      </p>
                      <p className="mt-1 text-slate-900">
                        Verified Category:{" "}
                        <strong>{ver?.final_category || "Not yet verified"}</strong>
                      </p>
                      <p className="text-slate-900">
                        Verified Score:{" "}
                        <strong>
                          {ver?.verified_risk_percentage !== null &&
                          ver?.verified_risk_percentage !== undefined
                            ? `${ver.verified_risk_percentage}% (${ver.verified_risk_level})`
                            : `${assess.red_flag_percentage}% (unmodified)`}
                        </strong>
                      </p>
                      <p className="text-slate-600">
                        Verified By: {ver?.verified_by || "Pending"}
                      </p>
                    </div>
                  </div>

                  {/* Screenshot preview */}
                  {assess.scan_id && (
                    <div className="rounded-md border border-slate-200 bg-white p-3">
                      <p className="mb-2 text-xs font-semibold text-slate-700">
                        Captured Website Screenshot (Passive Evidence)
                      </p>
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={getScreenshotUrl(assess.scan_id)}
                        alt={`Screenshot of ${assess.domain}`}
                        className="max-h-64 w-full rounded border border-slate-200 object-contain bg-slate-100"
                      />
                    </div>
                  )}

                  {/* Per-flag checkboxes */}
                  <div>
                    <p className="mb-2 text-xs font-semibold text-slate-800">
                      Triggered Red Flags ({triggeredRules.length}) — Uncheck to
                      dismiss & recompute verified risk %
                    </p>
                    {triggeredRules.length === 0 ? (
                      <p className="text-xs text-slate-500">
                        No red flags triggered on this assessment.
                      </p>
                    ) : (
                      <div className="space-y-1.5">
                        {triggeredRules.map((rule) => {
                          const confirmed = !dismissedSet.has(rule.id);
                          return (
                            <label
                              key={rule.id}
                              className={`flex cursor-pointer items-start gap-2.5 rounded border p-2 text-xs ${
                                confirmed
                                  ? "border-slate-200 bg-white"
                                  : "border-slate-200 bg-slate-100 opacity-70"
                              }`}
                            >
                              <input
                                type="checkbox"
                                checked={confirmed}
                                onChange={() => handleToggleFlag(rule.id)}
                                className="mt-0.5 h-4 w-4 accent-blue-700"
                              />
                              <div className="flex-1">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-semibold text-slate-900">
                                    {rule.description}
                                  </span>
                                  <span className="font-mono text-[11px] text-slate-600">
                                    weight {rule.weight}
                                  </span>
                                </div>
                                <p className="text-slate-600">{rule.reason}</p>
                              </div>
                            </label>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* Remarks + Actions */}
                  <div className="space-y-3 rounded-md border border-slate-200 bg-slate-50 p-3">
                    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                      <div>
                        <label className="mb-1 block text-xs font-medium text-slate-700">
                          Reviewer Remarks (min 10 chars for Reject/Modify/False Positive)
                        </label>
                        <textarea
                          rows={2}
                          value={remarks}
                          onChange={(e) => setRemarks(e.target.value)}
                          placeholder="Enter verification rationale and evidence references..."
                          className="w-full rounded border border-slate-300 bg-white p-2 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-slate-700">
                          Category (if Modifying AI classification)
                        </label>
                        <select
                          value={modifiedCategory}
                          onChange={(e) => setModifiedCategory(e.target.value)}
                          className="h-9 w-full rounded border border-slate-300 bg-white px-2 text-xs"
                        >
                          {CATEGORIES.map((c) => (
                            <option key={c} value={c}>
                              {c}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    {actionErr && (
                      <div className="flex items-center gap-1.5 rounded border border-rose-300 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                        <XCircle className="h-4 w-4 shrink-0" />
                        <span>{actionErr}</span>
                      </div>
                    )}
                    {actionMsg && (
                      <div className="flex items-center gap-1.5 rounded border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
                        <CheckCircle2 className="h-4 w-4 shrink-0" />
                        <span>{actionMsg}</span>
                      </div>
                    )}

                    <div className="flex flex-wrap gap-2">
                      <Button
                        size="sm"
                        onClick={() =>
                          decisionMutation.mutate({ decision: "Confirmed" })
                        }
                        disabled={decisionMutation.isPending}
                        className="bg-emerald-700 hover:bg-emerald-800 text-white"
                      >
                        Accept AI (Confirm)
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          decisionMutation.mutate({
                            decision: "Modified",
                            final_category: modifiedCategory,
                          })
                        }
                        disabled={decisionMutation.isPending}
                      >
                        Modify Category
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          decisionMutation.mutate({ decision: "Needs Examination" })
                        }
                        disabled={decisionMutation.isPending}
                      >
                        Needs Further Examination
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          decisionMutation.mutate({ decision: "False Positive" })
                        }
                        disabled={decisionMutation.isPending}
                      >
                        Benign / False Positive
                      </Button>
                      <Button
                        size="sm"
                        variant="destructive"
                        onClick={() =>
                          decisionMutation.mutate({ decision: "Rejected" })
                        }
                        disabled={decisionMutation.isPending}
                      >
                        Reject
                      </Button>
                      <Button
                        size="sm"
                        onClick={() =>
                          decisionMutation.mutate({ decision: "ApproveNotice" })
                        }
                        disabled={
                          decisionMutation.isPending ||
                          (actorRole !== "supervisor" && actorRole !== "admin")
                        }
                        title="Requires Supervisor or Admin role (switch Role in header)"
                        className="bg-blue-700 hover:bg-blue-800 text-white"
                      >
                        Supervisor: Approve for Notice
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>

              {/* Verification History */}
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <History className="h-4 w-4 text-slate-600" />
                    Verification Audit History ({historyQuery.data?.length ?? 0})
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  {(historyQuery.data ?? []).length === 0 ? (
                    <p className="text-xs text-slate-500">
                      No verification actions recorded yet.
                    </p>
                  ) : (
                    <ul className="space-y-2 text-xs">
                      {(historyQuery.data ?? []).map((h) => (
                        <li
                          key={h.id}
                          className="rounded border border-slate-200 bg-slate-50 px-3 py-2"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-slate-900">
                              {h.action} — {h.actor} ({h.actor_role})
                            </span>
                            <span className="text-[11px] text-slate-500">
                              {new Date(h.created_at).toLocaleString()}
                            </span>
                          </div>
                          {h.remarks && (
                            <p className="mt-1 text-slate-700">Remarks: {h.remarks}</p>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </CardContent>
              </Card>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
