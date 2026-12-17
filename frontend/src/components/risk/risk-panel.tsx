"use client";

import React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  ExternalLink,
  Scale,
  Sparkles,
} from "lucide-react";
import {
  apiFetch,
  getApiClient,
  type EvaluatedRiskRule,
  type RiskAssessmentOut,
  type VerificationStateOut,
} from "@/lib/api/client";
import { useActor } from "@/lib/actor";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { ErrorState, LoadingState } from "@/components/common/state-views";

export function RiskLevelBadge({ level }: { level: string }) {
  const variant: BadgeProps["variant"] =
    level === "Critical"
      ? "critical"
      : level === "High"
      ? "high"
      : level === "Medium"
      ? "warning"
      : "success";
  return <Badge variant={variant}>{level}</Badge>;
}

const CATEGORY_LABELS: Record<string, string> = {
  domain_infrastructure: "Domain & Infrastructure",
  content: "Content & Behaviour",
  payment: "Payment Signals",
  correlation: "Correlation & History",
};

function RiskGauge({ percentage, level }: { percentage: number; level: string }) {
  const clamped = Math.max(0, Math.min(100, percentage));
  const strokeColor =
    level === "Critical"
      ? "#b91c1c"
      : level === "High"
      ? "#ea580c"
      : level === "Medium"
      ? "#d97706"
      : "#059669";
  const r = 42;
  const circumference = Math.PI * r;
  const dashOffset = circumference * (1 - clamped / 100);

  return (
    <div className="flex flex-col items-center">
      <svg viewBox="0 0 110 64" className="w-40" role="img" aria-label={`Risk score ${percentage}% ${level}`}>
        <path
          d="M 13 54 A 42 42 0 0 1 97 54"
          fill="none"
          stroke="#e2e8f0"
          strokeWidth="10"
          strokeLinecap="round"
        />
        <path
          d="M 13 54 A 42 42 0 0 1 97 54"
          fill="none"
          stroke={strokeColor}
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
        />
        <text
          x="55"
          y="46"
          textAnchor="middle"
          className="fill-slate-900 font-mono text-lg font-bold"
        >
          {clamped.toFixed(1)}%
        </text>
      </svg>
      <RiskLevelBadge level={level} />
    </div>
  );
}

export function RiskAssessmentContent({
  assessment,
}: {
  assessment: RiskAssessmentOut;
}) {
  const { actorName, actorRole } = useActor();
  const queryClient = useQueryClient();

  const verQuery = useQuery({
    queryKey: ["verify-state", assessment.id],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data } = await api.GET("/verify/{assessment_id}", {
        params: { path: { assessment_id: assessment.id } },
      });
      return (data ?? null) as VerificationStateOut | null;
    },
  });

  const toggleFlagMutation = useMutation({
    mutationFn: async (vars: { confirmed: string[]; dismissed: string[] }) => {
      const resp = await apiFetch(`/verify/${assessment.id}/flags`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Actor-Name": actorName,
          "X-Actor-Role": actorRole,
        },
        body: JSON.stringify({
          confirmed_flag_ids: vars.confirmed,
          dismissed_flag_ids: vars.dismissed,
          remarks: "Updated from Risk Assessment panel",
        }),
      });
      return (await resp.json()) as VerificationStateOut;
    },
    onSuccess: (data) => {
      queryClient.setQueryData(["verify-state", assessment.id], data);
      queryClient.invalidateQueries({ queryKey: ["verify-state", assessment.id] });
      queryClient.invalidateQueries({ queryKey: ["verify-queue"] });
    },
  });

  const dismissedSet = new Set(verQuery.data?.dismissed_flag_ids ?? []);
  const triggeredIds = (assessment.rules ?? [])
    .filter((r) => r.triggered)
    .map((r) => r.id);

  const handleToggleRule = (ruleId: string) => {
    const nextDismissed = new Set(dismissedSet);
    if (nextDismissed.has(ruleId)) nextDismissed.delete(ruleId);
    else nextDismissed.add(ruleId);
    const nextConfirmed = triggeredIds.filter((id) => !nextDismissed.has(id));
    toggleFlagMutation.mutate({
      confirmed: nextConfirmed,
      dismissed: Array.from(nextDismissed),
    });
  };

  const grouped = (assessment.rules ?? []).reduce<Record<string, EvaluatedRiskRule[]>>(
    (acc, rule) => {
      const cat = rule.category || "content";
      if (!acc[cat]) acc[cat] = [];
      acc[cat].push(rule);
      return acc;
    },
    {}
  );

  return (
    <div className="space-y-4 text-xs">
      {/* Mandatory Human Verification Banner */}
      <div className="flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-950">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
        <div>
          <p className="font-semibold">
            AI recommendation, human verification pending
          </p>
          <p className="text-[11px] text-amber-900">
            Risk score, website classification, and recommended action are decision-support recommendations only. A human investigator must verify before any enforcement or notice action.
          </p>
        </div>
      </div>

      {/* Top Gauge + Classification + Action */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div className="flex flex-col items-center justify-center rounded-md border border-slate-200 bg-slate-50 p-4">
          <RiskGauge
            percentage={assessment.red_flag_percentage}
            level={assessment.risk_level}
          />
          <p className="mt-2 text-center font-mono text-[11px] text-slate-600">
            {assessment.number_of_red_flags} triggered /{" "}
            {assessment.number_of_applicable_criteria} applicable · Weight{" "}
            {assessment.weighted_score}/{assessment.applicable_weight}
          </p>
        </div>

        <div className="rounded-md border border-slate-200 bg-white p-4 space-y-2 md:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-blue-700" />
              <span className="font-semibold text-slate-900">
                AI-Recommended Website Type:
              </span>
              <Badge variant="info">{assessment.ai_website_type}</Badge>
              <span className="font-mono text-slate-700">
                ({Math.round(assessment.ai_confidence * 100)}% confidence)
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              <span className="text-[11px] text-slate-500">Recommended Action:</span>
              <Badge
                variant={
                  assessment.recommended_action === "Notice" ||
                  assessment.recommended_action === "Block"
                    ? "critical"
                    : assessment.recommended_action === "Verify"
                    ? "warning"
                    : "success"
                }
              >
                {assessment.recommended_action} (Recommendation only)
              </Badge>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-2 pt-1 sm:grid-cols-2">
            <div className="rounded border border-slate-200 bg-slate-50 p-2.5">
              <p className="text-[11px] font-semibold text-slate-600">
                Deterministic Rule-Based Classifier
              </p>
              <p className="mt-0.5 font-medium text-slate-900">
                {assessment.rule_based_type} (
                {Math.round(assessment.rule_based_confidence * 100)}%)
              </p>
            </div>
            <div className="rounded border border-slate-200 bg-slate-50 p-2.5">
              <p className="text-[11px] font-semibold text-slate-600">
                Local Ollama LLM Second Opinion
              </p>
              {assessment.llm_fallback_used ? (
                <p className="mt-0.5 text-amber-800">
                  Fallback active — LLM unavailable (
                  {assessment.llm_fallback_reason ?? "offline"})
                </p>
              ) : (
                <p className="mt-0.5 font-medium text-slate-900">
                  {assessment.llm_type} (
                  {Math.round((assessment.llm_confidence ?? 0) * 100)}%)
                </p>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2 text-[11px]">
            <span className="font-semibold text-slate-600">Agreement:</span>
            {assessment.classifier_agreement === "agree" ? (
              <Badge variant="success">
                <CheckCircle2 className="mr-1 h-3 w-3" /> Agree
              </Badge>
            ) : assessment.classifier_agreement === "disagree" ? (
              <Badge variant="critical">Disagree — Review Needed</Badge>
            ) : (
              <Badge variant="warning">Rule-only fallback</Badge>
            )}
          </div>

          <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-slate-700">
            {(assessment.ai_reasoning ?? []).map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </div>
      </div>

      {/* Rules Grouped by Category */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="font-semibold text-slate-900">
            Weighted Risk Rules Breakdown (check/uncheck triggered flags to recompute verified %)
          </p>
          {verQuery.data?.verified_risk_percentage !== null &&
          verQuery.data?.verified_risk_percentage !== undefined ? (
            <div className="flex items-center gap-2 text-xs">
              <Badge variant="outline">
                AI Score: {assessment.red_flag_percentage}% ({assessment.risk_level})
              </Badge>
              <Badge variant="info">
                Verified Score: {verQuery.data.verified_risk_percentage}% (
                {verQuery.data.verified_risk_level})
              </Badge>
            </div>
          ) : null}
        </div>
        {Object.entries(grouped).map(([cat, rules]) => (
          <div key={cat} className="rounded-md border border-slate-200 bg-white">
            <div className="border-b border-slate-100 bg-slate-50 px-3 py-2 font-semibold text-slate-800">
              {CATEGORY_LABELS[cat] ?? cat} (
              {rules.filter((r) => r.triggered).length} /{" "}
              {rules.filter((r) => r.applicable).length} triggered)
            </div>
            <div className="divide-y divide-slate-100">
              {rules.map((r) => {
                const isDismissed = r.triggered && dismissedSet.has(r.id);
                return (
                <div
                  key={r.id}
                  className={`flex flex-wrap items-center justify-between gap-2 px-3 py-2 ${
                    r.triggered && !isDismissed ? "bg-orange-50/60" : isDismissed ? "bg-slate-100 opacity-75" : ""
                  }`}
                >
                  <div className="flex min-w-0 flex-1 items-start gap-2">
                    {r.triggered ? (
                      <input
                        type="checkbox"
                        aria-label={`Confirm flag ${r.description}`}
                        checked={!isDismissed}
                        onChange={() => handleToggleRule(r.id)}
                        className="mt-1 h-4 w-4 accent-blue-700"
                      />
                    ) : null}
                    <div className="min-w-0 flex-1">
                      <p className="font-medium text-slate-900">{r.description}</p>
                      <p className="text-[11px] text-slate-600">{r.reason}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <Badge variant="outline">Wt: {r.weight}</Badge>
                    <Badge
                      variant={
                        r.triggered
                          ? "critical"
                          : r.applicable
                          ? "secondary"
                          : "outline"
                      }
                    >
                      {r.triggered
                        ? "Triggered"
                        : r.applicable
                        ? "Clear"
                        : "N/A"}
                    </Badge>
                    {r.evidence_ref ? (
                      <Link
                        href={
                          r.evidence_ref.startsWith("/investigation")
                            ? r.evidence_ref
                            : `/intelligence`
                        }
                        className="inline-flex items-center gap-0.5 text-[11px] text-blue-700 hover:underline"
                      >
                        Evidence <ExternalLink className="h-3 w-3" />
                      </Link>
                    ) : null}
                  </div>
                </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function RiskAssessmentPanelForScan({ scanId }: { scanId: number }) {
  const { actorName, actorRole } = useActor();
  const queryClient = useQueryClient();

  const assessmentsQuery = useQuery({
    queryKey: ["assessments"],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/assessments");
      if (error || !data) throw new Error("Failed to load risk assessments.");
      return data;
    },
  });

  const existing = assessmentsQuery.data?.items.find((a) => a.scan_id === scanId);

  const assessMutation = useMutation({
    mutationFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.POST("/assess/{scan_id}", {
        params: { path: { scan_id: scanId }, query: { use_llm: true } },
      });
      if (error || !data) throw new Error("Risk assessment failed.");
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["assessments"] });
      queryClient.invalidateQueries({ queryKey: ["records"] });
    },
  });

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2">
              <Scale className="h-4 w-4 text-blue-700" />
              <span>Risk Assessment & Website Classification</span>
            </CardTitle>
            <CardDescription>
              Weighted YAML risk rules + deterministic & local LLM dual classification
            </CardDescription>
          </div>
          <Button
            type="button"
            size="sm"
            disabled={assessMutation.isPending}
            onClick={() => assessMutation.mutate()}
          >
            <Sparkles className="h-3.5 w-3.5" />
            {assessMutation.isPending
              ? "Assessing..."
              : existing
              ? "Re-run Assessment"
              : "Run Risk Assessment"}
          </Button>
        </div>
      </CardHeader>
      <CardContent>
        {assessmentsQuery.isLoading ? (
          <LoadingState label="Checking risk assessment..." />
        ) : assessMutation.isError ? (
          <ErrorState message={(assessMutation.error as Error).message} />
        ) : existing ? (
          <RiskAssessmentContent assessment={existing} />
        ) : (
          <div className="rounded border border-dashed border-slate-200 bg-slate-50 p-6 text-center text-xs text-slate-600">
            No risk assessment computed for this scan yet. Click &ldquo;Run Risk Assessment&rdquo; above.
          </div>
        )}
      </CardContent>
    </Card>
  );
}
