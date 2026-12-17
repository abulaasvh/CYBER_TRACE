"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  Cpu,
  ExternalLink,
  Globe,
  Info,
  Network,
  Sparkles,
} from "lucide-react";
import { getApiClient, type IndicatorOut } from "@/lib/api/client";
import { useActor } from "@/lib/actor";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  StatusBadge,
} from "@/components/common/state-views";

interface HighlightSpan {
  start: number;
  end: number;
  types: string[];
  normalizedValues: string[];
  sources: string[];
  confidence: number;
}

const TYPE_STYLE_MAP: Record<string, string> = {
  url: "bg-blue-100 text-blue-950 border-b-2 border-blue-600",
  domain: "bg-indigo-100 text-indigo-950 border-b-2 border-indigo-600",
  upi: "bg-amber-100 text-amber-950 border-b-2 border-amber-600",
  payment_link: "bg-orange-100 text-orange-950 border-b-2 border-orange-600",
  phone: "bg-emerald-100 text-emerald-950 border-b-2 border-emerald-600",
  telegram: "bg-sky-100 text-sky-950 border-b-2 border-sky-600",
  whatsapp: "bg-teal-100 text-teal-950 border-b-2 border-teal-600",
  instagram: "bg-rose-100 text-rose-950 border-b-2 border-rose-600",
  facebook: "bg-blue-100 text-blue-950 border-b-2 border-blue-500",
  email: "bg-slate-200 text-slate-900 border-b-2 border-slate-600",
  crypto_wallet: "bg-purple-100 text-purple-950 border-b-2 border-purple-600",
  qr_mention: "bg-amber-100 text-amber-950 border-b-2 border-amber-500",
};

function buildHighlightSegments(
  narrative: string,
  indicators: IndicatorOut[]
): Array<{ text: string; span: HighlightSpan | null }> {
  const rawSpans: HighlightSpan[] = [];
  for (const ind of indicators) {
    for (const off of ind.offsets ?? []) {
      if (off.start >= 0 && off.end > off.start && off.end <= narrative.length) {
        rawSpans.push({
          start: off.start,
          end: off.end,
          types: [ind.indicator_type],
          normalizedValues: [ind.normalized_value],
          sources: ind.sources ?? [ind.source],
          confidence: ind.confidence,
        });
      }
    }
  }

  if (rawSpans.length === 0) {
    return [{ text: narrative, span: null }];
  }

  // Sort by start ascending, then longest span first
  rawSpans.sort((a, b) => a.start - b.start || b.end - b.start - (a.end - a.start));

  // Merge exact/nested overlapping spans cleanly so text is never duplicated
  const merged: HighlightSpan[] = [];
  for (const sp of rawSpans) {
    const last = merged[merged.length - 1];
    if (!last || sp.start >= last.end) {
      merged.push({ ...sp });
    } else {
      last.end = Math.max(last.end, sp.end);
      for (const t of sp.types) {
        if (!last.types.includes(t)) last.types.push(t);
      }
      for (const v of sp.normalizedValues) {
        if (!last.normalizedValues.includes(v)) last.normalizedValues.push(v);
      }
      for (const s of sp.sources) {
        if (!last.sources.includes(s)) last.sources.push(s);
      }
      last.confidence = Math.max(last.confidence, sp.confidence);
    }
  }

  const segments: Array<{ text: string; span: HighlightSpan | null }> = [];
  let cursor = 0;
  for (const sp of merged) {
    if (sp.start > cursor) {
      segments.push({ text: narrative.slice(cursor, sp.start), span: null });
    }
    segments.push({ text: narrative.slice(sp.start, sp.end), span: sp });
    cursor = sp.end;
  }
  if (cursor < narrative.length) {
    segments.push({ text: narrative.slice(cursor), span: null });
  }
  return segments;
}

const SOURCE_LABEL: Record<string, string> = {
  regex: "Regex",
  nlp: "spaCy (EN)",
  llm: "Ollama LLM",
};

export default function ComplaintDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const complaintId = Number(params.id);
  const { actorName, actorRole } = useActor();
  const queryClient = useQueryClient();
  const [scanningIndicatorId, setScanningIndicatorId] = useState<number | null>(null);

  const detailQuery = useQuery({
    queryKey: ["complaint", complaintId],
    enabled: Number.isFinite(complaintId) && complaintId > 0,
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/complaints/{complaint_id}", {
        params: { path: { complaint_id: complaintId } },
      });
      if (error || !data) {
        throw new Error("Failed to load complaint details.");
      }
      return data;
    },
  });

  const indicatorsQuery = useQuery({
    queryKey: ["complaint-indicators", complaintId],
    enabled: Number.isFinite(complaintId) && complaintId > 0,
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET(
        "/complaints/{complaint_id}/indicators",
        {
          params: { path: { complaint_id: complaintId } },
        }
      );
      if (error || !data) {
        throw new Error("Failed to load extracted indicators.");
      }
      return data;
    },
  });

  const relatedQuery = useQuery({
    queryKey: ["complaint-related", complaintId],
    enabled: Number.isFinite(complaintId) && complaintId > 0,
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET(
        "/complaints/{complaint_id}/related",
        {
          params: { path: { complaint_id: complaintId } },
        }
      );
      if (error || !data) {
        throw new Error("Failed to load related complaints.");
      }
      return data;
    },
  });

  const extractMutation = useMutation({
    mutationFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.POST("/analyze", {
        body: {
          complaint_ids: [complaintId],
          analyze_all: false,
          use_llm: true,
        },
      });
      if (error || !data) {
        throw new Error("Extraction request failed.");
      }
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["complaint", complaintId] });
      queryClient.invalidateQueries({
        queryKey: ["complaint-indicators", complaintId],
      });
      queryClient.invalidateQueries({
        queryKey: ["complaint-related", complaintId],
      });
      queryClient.invalidateQueries({ queryKey: ["complaints"] });
    },
  });

  const scanSiteMutation = useMutation({
    mutationFn: async (indicatorId: number) => {
      setScanningIndicatorId(indicatorId);
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.POST("/scan", {
        body: {
          indicator_ids: [indicatorId],
          complaint_ids: [],
          urls: [],
          scan_all_selected_indicators: false,
        },
      });
      if (error || !data) throw new Error("Website scan failed.");
      return data;
    },
    onSuccess: (data) => {
      setScanningIndicatorId(null);
      queryClient.invalidateQueries({ queryKey: ["scans"] });
      const scanId = data.scans[0]?.id;
      if (scanId) {
        router.push(`/investigation?scan_id=${scanId}`);
      }
    },
    onError: () => {
      setScanningIndicatorId(null);
    },
  });

  const indicators = indicatorsQuery.data?.indicators ?? [];
  const narrative = detailQuery.data?.crime_additional_info ?? "";
  const segments = useMemo(
    () => buildHighlightSegments(narrative, indicators),
    [narrative, indicators]
  );

  if (!Number.isFinite(complaintId) || complaintId <= 0) {
    return (
      <ErrorState
        title="Invalid complaint ID"
        message="Select a valid complaint from the Upload & Complaints table."
      />
    );
  }

  if (detailQuery.isLoading || indicatorsQuery.isLoading) {
    return <LoadingState label="Loading complaint narrative and extracted indicators..." />;
  }

  if (detailQuery.isError) {
    return (
      <ErrorState
        message={(detailQuery.error as Error).message}
        onRetry={() => detailQuery.refetch()}
      />
    );
  }

  const complaint = detailQuery.data!;
  const fallbackUsed =
    indicatorsQuery.data?.fallback_used ||
    complaint.extraction_mode === "regex_fallback";

  return (
    <div className="space-y-5">
      {/* Top Breadcrumb & Actions */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-blue-700 hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Complaints Queue
          </Link>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-mono text-xl font-bold text-slate-900">
              {complaint.complaint_ref}
            </h1>
            <StatusBadge status={complaint.status} />
            <Badge variant="outline">{complaint.district}</Badge>
            <Badge variant="secondary">{complaint.category_reported}</Badge>
          </div>
        </div>

        <Button
          type="button"
          size="sm"
          onClick={() => extractMutation.mutate()}
          disabled={extractMutation.isPending}
        >
          <Sparkles className="h-3.5 w-3.5" />
          {extractMutation.isPending
            ? "Running Extraction..."
            : indicators.length > 0
            ? "Re-run Extraction"
            : "Run Extraction"}
        </Button>
      </div>

      {/* Fallback Warning Banner */}
      {fallbackUsed ? (
        <div
          role="status"
          className="flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 p-4 text-xs text-amber-950"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
          <div>
            <p className="font-semibold">
              Regex-Only Fallback Active (Local Ollama LLM Unreachable)
            </p>
            <p className="mt-0.5 text-amber-900">
              Ollama was unavailable during extraction, so indicators were extracted via deterministic regex patterns plus English spaCy cleanup. Mixed Tamil/English indicators were captured by regex.
            </p>
          </div>
        </div>
      ) : null}

      {/* AI-Assisted Extraction Label */}
      <div className="flex items-start gap-3 rounded-lg border border-blue-200 bg-blue-50/70 p-3.5 text-xs text-slate-800">
        <Cpu className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
        <div className="space-y-0.5">
          <p className="font-semibold text-slate-900">
            AI-assisted extraction (Investigative Leads — Requires Human Verification)
          </p>
          <p className="text-slate-600">
            Indicators are extracted across three layers: <strong>Regex</strong> (URLs, obfuscated domains, UPI, Indian phones, Telegram/WhatsApp/IG/FB, payment & crypto cues), <strong>spaCy (EN)</strong> (English entity hints & false-positive cleanup), and <strong>Ollama LLM</strong> (local JSON context). Each row displays the layer(s) that found it and confidence.
          </p>
        </div>
      </div>

      {extractMutation.isError ? (
        <ErrorState
          title="Extraction failed"
          message={(extractMutation.error as Error).message}
        />
      ) : null}

      {/* Complaint Metadata + Highlighted Narrative */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Crime Additional Information (Highlighted Indicators)</CardTitle>
            <CardDescription>
              Extracted cyber indicators are highlighted in-place using stored character offsets. Hover a highlight to inspect type, normalized value, and confidence.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="rounded-md border border-slate-200 bg-slate-50 p-4 text-sm leading-7 text-slate-900">
              {segments.map((seg, idx) => {
                if (!seg.span) {
                  return <React.Fragment key={idx}>{seg.text}</React.Fragment>;
                }
                const primaryType = seg.span.types[0];
                const styleClass =
                  TYPE_STYLE_MAP[primaryType] ??
                  "bg-blue-100 text-blue-950 border-b-2 border-blue-600";
                const title = `${seg.span.types.join(" + ")} → ${seg.span.normalizedValues.join(", ")} (${Math.round(
                  seg.span.confidence * 100
                )}% via ${seg.span.sources.join(", ")})`;
                return (
                  <mark
                    key={idx}
                    title={title}
                    className={`mx-0.5 inline rounded px-1 py-0.5 font-mono text-[13px] font-medium ${styleClass}`}
                  >
                    {seg.text}
                    <span className="ml-1 rounded bg-white/80 px-1 text-[10px] font-sans font-semibold uppercase text-slate-700">
                      {seg.span.types.join("/")}
                    </span>
                  </mark>
                );
              })}
            </div>

            {Object.keys(indicatorsQuery.data?.counts_by_type ?? {}).length > 0 ? (
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <span className="font-medium text-slate-600">Summary:</span>
                {Object.entries(indicatorsQuery.data!.counts_by_type).map(
                  ([type, count]) => (
                    <Badge key={type} variant="outline">
                      {type}: {count}
                    </Badge>
                  )
                )}
              </div>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Complaint Record Metadata</CardTitle>
            <CardDescription>Synthetic NCRP intake fields</CardDescription>
          </CardHeader>
          <CardContent>
            <dl className="space-y-2.5 text-xs">
              <div className="flex justify-between gap-2 border-b border-slate-100 pb-2">
                <dt className="text-slate-500">Complaint ID</dt>
                <dd className="font-mono font-semibold text-slate-900">
                  {complaint.complaint_ref}
                </dd>
              </div>
              <div className="flex justify-between gap-2 border-b border-slate-100 pb-2">
                <dt className="text-slate-500">District</dt>
                <dd className="font-medium text-slate-900">{complaint.district}</dd>
              </div>
              <div className="flex justify-between gap-2 border-b border-slate-100 pb-2">
                <dt className="text-slate-500">Category</dt>
                <dd className="text-right font-medium text-slate-900">
                  {complaint.category_reported}
                </dd>
              </div>
              <div className="flex justify-between gap-2 border-b border-slate-100 pb-2">
                <dt className="text-slate-500">Sub Category</dt>
                <dd className="text-right text-slate-800">
                  {complaint.sub_category ?? "—"}
                </dd>
              </div>
              <div className="flex justify-between gap-2 border-b border-slate-100 pb-2">
                <dt className="text-slate-500">Amount Lost</dt>
                <dd className="font-mono font-semibold text-slate-900">
                  {complaint.amount_lost != null
                    ? `₹${complaint.amount_lost.toLocaleString("en-IN")}`
                    : "—"}
                </dd>
              </div>
              <div className="flex justify-between gap-2 border-b border-slate-100 pb-2">
                <dt className="text-slate-500">Incident Date</dt>
                <dd className="text-slate-800">{complaint.incident_date ?? "—"}</dd>
              </div>
              <div className="flex justify-between gap-2 border-b border-slate-100 pb-2">
                <dt className="text-slate-500">Reporter Alias</dt>
                <dd className="text-slate-800">{complaint.complainant_alias ?? "—"}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Extraction Mode</dt>
                <dd>
                  <Badge variant={fallbackUsed ? "warning" : "info"}>
                    {complaint.extraction_mode ?? "Not run"}
                  </Badge>
                </dd>
              </div>
            </dl>
          </CardContent>
        </Card>
      </div>

      {/* Extracted Indicators Table */}
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>Extracted Cyber Indicators ({indicators.length})</CardTitle>
              <CardDescription>
                AI-assisted extraction outputs merged across layers with highest confidence preserved.
              </CardDescription>
            </div>
            <Badge variant="info" className="gap-1">
              <Info className="h-3 w-3" />
              AI-assisted extraction
            </Badge>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {indicatorsQuery.isError ? (
            <div className="p-5">
              <ErrorState
                message={(indicatorsQuery.error as Error).message}
                onRetry={() => indicatorsQuery.refetch()}
              />
            </div>
          ) : indicators.length === 0 ? (
            <div className="p-5">
              <EmptyState
                title="No indicators extracted for this complaint yet"
                description="Click 'Run Extraction' above to parse URLs, domains, UPI handles, phone numbers, and social channels."
                action={
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => extractMutation.mutate()}
                    disabled={extractMutation.isPending}
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    Run Extraction
                  </Button>
                }
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Type</TableHead>
                  <TableHead>Normalized Value</TableHead>
                  <TableHead>Raw Value</TableHead>
                  <TableHead>Layer(s)</TableHead>
                  <TableHead>Confidence</TableHead>
                  <TableHead>Context / Notes</TableHead>
                  <TableHead className="text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {indicators.map((ind) => {
                  const pct = Math.round(ind.confidence * 100);
                  const layers =
                    ind.sources && ind.sources.length > 0
                      ? ind.sources
                      : [ind.source];
                  return (
                    <TableRow key={ind.id}>
                      <TableCell className="whitespace-nowrap">
                        <Badge variant="outline" className="uppercase">
                          {ind.indicator_type}
                        </Badge>
                      </TableCell>
                      <TableCell className="font-mono font-semibold text-slate-900">
                        {ind.normalized_value}
                      </TableCell>
                      <TableCell className="font-mono text-slate-600">
                        {ind.value}
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        <div className="flex flex-wrap gap-1">
                          {layers.map((layer) => (
                            <Badge
                              key={layer}
                              variant={
                                layer === "llm"
                                  ? "info"
                                  : layer === "nlp"
                                  ? "success"
                                  : "secondary"
                              }
                            >
                              {SOURCE_LABEL[layer] ?? layer}
                            </Badge>
                          ))}
                        </div>
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        <div className="flex items-center gap-2">
                          <div className="h-1.5 w-16 overflow-hidden rounded-full bg-slate-200">
                            <div
                              className="h-full bg-blue-700"
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                          <span className="font-mono font-medium text-slate-800">
                            {pct}%
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="text-slate-600">
                        {ind.context_note ?? "—"}
                      </TableCell>
                      <TableCell className="whitespace-nowrap text-right">
                        {ind.indicator_type === "url" ||
                        ind.indicator_type === "domain" ? (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={scanSiteMutation.isPending}
                            onClick={() => scanSiteMutation.mutate(ind.id)}
                          >
                            <Globe className="h-3 w-3" />
                            {scanningIndicatorId === ind.id
                              ? "Scanning..."
                              : "Scan this site"}
                          </Button>
                        ) : (
                          <span className="text-[11px] text-slate-400">—</span>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Related Complaints Section (Module 3) */}
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle className="flex items-center gap-2">
                <Network className="h-4 w-4 text-blue-700" />
                <span>
                  Related Complaints ({relatedQuery.data?.related.length ?? 0})
                </span>
              </CardTitle>
              <CardDescription>
                Possible investigative relationships via shared indicators or look-alike domains (requires human verification).
              </CardDescription>
            </div>
            {relatedQuery.data?.campaign_id ? (
              <Link
                href={`/graph?campaign_id=${relatedQuery.data.campaign_id}`}
                className="inline-flex items-center gap-1.5 rounded-md border border-blue-300 bg-blue-50 px-3 py-1.5 text-xs font-medium text-blue-800 hover:bg-blue-100"
              >
                <Network className="h-3.5 w-3.5" />
                View {relatedQuery.data.campaign_name} in Graph
              </Link>
            ) : null}
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {relatedQuery.isLoading ? (
            <div className="p-5">
              <LoadingState label="Checking correlated complaints..." />
            </div>
          ) : relatedQuery.isError ? (
            <div className="p-5">
              <ErrorState
                message={(relatedQuery.error as Error).message}
                onRetry={() => relatedQuery.refetch()}
              />
            </div>
          ) : (relatedQuery.data?.related.length ?? 0) === 0 ? (
            <div className="p-5">
              <EmptyState
                title="No related complaints found"
                description="No other complaints share non-generic indicators or look-alike domains with this record."
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Complaint ID</TableHead>
                  <TableHead>District</TableHead>
                  <TableHead>Category</TableHead>
                  <TableHead>Shared Values</TableHead>
                  <TableHead>Possible Relation Reason</TableHead>
                  <TableHead>Confidence</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {relatedQuery.data!.related.slice(0, 15).map((rel) => (
                  <TableRow key={rel.complaint_id}>
                    <TableCell className="whitespace-nowrap font-mono font-semibold">
                      <Link
                        href={`/complaints/${rel.complaint_id}`}
                        className="inline-flex items-center gap-1 text-blue-700 hover:underline"
                      >
                        {rel.complaint_ref}
                        <ExternalLink className="h-3 w-3" />
                      </Link>
                    </TableCell>
                    <TableCell className="whitespace-nowrap">{rel.district}</TableCell>
                    <TableCell>{rel.category_reported}</TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1">
                        {rel.shared_values.map((val) => (
                          <Badge key={val} variant="outline" className="font-mono">
                            {val}
                          </Badge>
                        ))}
                      </div>
                    </TableCell>
                    <TableCell className="text-slate-700">
                      {rel.relation_reasons.join("; ")}
                    </TableCell>
                    <TableCell className="whitespace-nowrap font-mono">
                      {Math.round(rel.confidence * 100)}%
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
