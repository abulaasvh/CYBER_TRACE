"use client";

import React, { useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileSpreadsheet,
  Loader2,
  Search,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import {
  API_BASE_URL,
  apiFetch,
  getApiClient,
  IS_DEMO_MODE,
  type AnalyzeResponse,
  type UploadCommitResponse,
  type UploadPreviewResponse,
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
import { Input } from "@/components/ui/input";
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

const PAGE_SIZE = 20;

export default function UploadAndComplaintsPage() {
  const { actorName, actorRole } = useActor();
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [previewData, setPreviewData] = useState<UploadPreviewResponse | null>(null);
  const [commitResult, setCommitResult] = useState<UploadCommitResponse | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [analyzeResult, setAnalyzeResult] = useState<AnalyzeResponse | null>(null);
  const [analyzeError, setAnalyzeError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [district, setDistrict] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(0);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);

  const complaintsQuery = useQuery({
    queryKey: ["complaints", search, district, statusFilter, page],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/complaints", {
        params: {
          query: {
            search: search.trim() || undefined,
            district: district || undefined,
            status: statusFilter || undefined,
            limit: PAGE_SIZE,
            offset: page * PAGE_SIZE,
          },
        },
      });
      if (error || !data) {
        throw new Error("Failed to fetch complaints from backend.");
      }
      return data;
    },
  });

  const previewMutation = useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      const res = IS_DEMO_MODE
        ? await apiFetch(`/upload/preview`, { method: "POST" })
        : await fetch(`${API_BASE_URL}/complaints/upload?preview=true`, {
            method: "POST",
            headers: {
              "X-Actor-Name": actorName,
              "X-Actor-Role": actorRole,
            },
            body: formData,
          });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || `Preview failed (${res.status})`);
      }
      return (await res.json()) as UploadPreviewResponse;
    },
    onSuccess: (data) => {
      setPreviewData(data);
      setCommitResult(null);
      setUploadError(null);
    },
    onError: (err: Error) => {
      setPreviewData(null);
      setUploadError(err.message);
    },
  });

  const commitMutation = useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      const res = IS_DEMO_MODE
        ? await apiFetch(`/upload/commit`, { method: "POST" })
        : await fetch(`${API_BASE_URL}/complaints/upload?preview=false`, {
            method: "POST",
            headers: {
              "X-Actor-Name": actorName,
              "X-Actor-Role": actorRole,
            },
            body: formData,
          });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        const msg =
          typeof body.detail === "string"
            ? body.detail
            : body.detail?.message || `Upload failed (${res.status})`;
        throw new Error(msg);
      }
      return (await res.json()) as UploadCommitResponse;
    },
    onSuccess: (data) => {
      setCommitResult(data);
      setPreviewData(null);
      setSelectedFile(null);
      setUploadError(null);
      setPage(0);
      queryClient.invalidateQueries({ queryKey: ["complaints"] });
    },
    onError: (err: Error) => {
      setUploadError(err.message);
    },
  });

  const analyzeMutation = useMutation({
    mutationFn: async (payload: { complaint_ids: number[]; analyze_all: boolean }) => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.POST("/analyze", {
        body: {
          complaint_ids: payload.complaint_ids,
          analyze_all: payload.analyze_all,
          use_llm: true,
        },
      });
      if (error || !data) {
        throw new Error("Indicator extraction failed.");
      }
      return data;
    },
    onSuccess: (data) => {
      setAnalyzeResult(data);
      setAnalyzeError(null);
      queryClient.invalidateQueries({ queryKey: ["complaints"] });
      queryClient.invalidateQueries({ queryKey: ["complaint"] });
      queryClient.invalidateQueries({ queryKey: ["complaint-indicators"] });
    },
    onError: (err: Error) => {
      setAnalyzeError(err.message);
    },
  });

  function handleFileChosen(file: File | undefined) {
    if (!file) return;
    setSelectedFile(file);
    setCommitResult(null);
    setUploadError(null);
    previewMutation.mutate(file);
  }

  function clearFile() {
    setSelectedFile(null);
    setPreviewData(null);
    setUploadError(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  }

  const items = complaintsQuery.data?.items ?? [];
  const total = complaintsQuery.data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const allOnPageSelected = useMemo(
    () => items.length > 0 && items.every((row) => selectedIds.includes(row.id)),
    [items, selectedIds]
  );

  function toggleRow(id: number) {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  }

  function toggleAllOnPage() {
    if (allOnPageSelected) {
      const pageIds = new Set(items.map((i) => i.id));
      setSelectedIds((prev) => prev.filter((id) => !pageIds.has(id)));
    } else {
      const merged = new Set([...selectedIds, ...items.map((i) => i.id)]);
      setSelectedIds(Array.from(merged));
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Complaint Ingestion & Triage Queue
          </h1>
          <p className="text-xs text-slate-600">
            Upload NCRP-style CSV or XLSX exports, validate schema columns, and run indicator extraction on selected complaints.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="outline">
            Total Complaints: {complaintsQuery.data ? total : "—"}
          </Badge>
          {selectedIds.length > 0 ? (
            <Badge variant="info">{selectedIds.length} Selected</Badge>
          ) : null}
        </div>
      </div>

      {/* Upload Dropzone & Preview */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <FileSpreadsheet className="h-4 w-4 text-blue-700" />
            <span>NCRP Export Upload (CSV / XLSX)</span>
          </CardTitle>
          <CardDescription>
            Required columns: <code className="font-mono text-slate-800">Complaint ID</code> and{" "}
            <code className="font-mono text-slate-800">Crime Additional Information</code>. Optional: District, Category, Sub Category, Amount Lost, Incident Date.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              handleFileChosen(e.dataTransfer.files?.[0]);
            }}
            className={`flex flex-col items-center justify-center rounded-lg border-2 border-dashed p-6 text-center transition-colors ${
              dragActive
                ? "border-blue-600 bg-blue-50"
                : "border-slate-300 bg-slate-50/70 hover:bg-slate-50"
            }`}
          >
            <Upload className="mb-2 h-7 w-7 text-blue-700" />
            <p className="text-sm font-medium text-slate-800">
              Drag and drop an NCRP CSV or XLSX file here
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Synthetic dataset only — never upload real citizen PII.
            </p>
            <div className="mt-3 flex items-center gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv,.xlsx"
                aria-label="Select NCRP CSV or XLSX file"
                className="hidden"
                onChange={(e) => handleFileChosen(e.target.files?.[0])}
              />
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => fileInputRef.current?.click()}
                disabled={previewMutation.isPending || commitMutation.isPending}
              >
                Choose File
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() =>
                  handleFileChosen(
                    new File(["sample"], "sample_ncrp_tn_demo.csv", {
                      type: "text/csv",
                    })
                  )
                }
                disabled={previewMutation.isPending || commitMutation.isPending}
              >
                Use sample file
              </Button>
              {selectedFile ? (
                <Button type="button" variant="ghost" size="sm" onClick={clearFile}>
                  <X className="h-3.5 w-3.5" />
                  Clear ({selectedFile.name})
                </Button>
              ) : null}
            </div>
          </div>

          {previewMutation.isPending ? (
            <LoadingState label="Validating columns and parsing preview rows..." />
          ) : null}

          {uploadError ? (
            <ErrorState title="Upload validation error" message={uploadError} />
          ) : null}

          {commitResult ? (
            <div
              role="status"
              className="flex items-start gap-3 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-950"
            >
              <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700" />
              <div>
                <p className="font-semibold">
                  Batch #{commitResult.batch_id} imported ({commitResult.filename})
                </p>
                <p className="mt-0.5">
                  Inserted <strong>{commitResult.inserted_count}</strong> new complaints; skipped{" "}
                  <strong>{commitResult.skipped_duplicates}</strong> duplicate Complaint IDs.
                </p>
              </div>
            </div>
          ) : null}

          {previewData ? (
            <div className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">
                    Column Validation & Preview ({previewData.filename})
                  </h3>
                  <p className="text-xs text-slate-600">
                    {previewData.total_rows} total rows detected ({previewData.file_type.toUpperCase()})
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant={previewData.is_valid ? "success" : "critical"}>
                    {previewData.is_valid ? "Schema Valid" : "Validation Failed"}
                  </Badge>
                  <Button
                    type="button"
                    size="sm"
                    disabled={
                      !previewData.is_valid ||
                      !selectedFile ||
                      commitMutation.isPending
                    }
                    onClick={() => selectedFile && commitMutation.mutate(selectedFile)}
                  >
                    {commitMutation.isPending ? "Importing..." : "Confirm & Import"}
                  </Button>
                </div>
              </div>

              <div className="flex flex-wrap gap-1.5 text-[11px]">
                <span className="font-medium text-slate-600">Detected Columns:</span>
                {(previewData.detected_columns ?? []).map((col) => (
                  <Badge key={col} variant="secondary">
                    {col}
                  </Badge>
                ))}
              </div>

              {(previewData.validation_errors ?? []).length > 0 ? (
                <div className="rounded border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                  <p className="font-semibold">Validation Issues:</p>
                  <ul className="mt-1 list-disc pl-4">
                    {(previewData.validation_errors ?? []).map((err, i) => (
                      <li key={i}>{err}</li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {(previewData.preview_rows ?? []).length > 0 ? (
                <div className="rounded border border-slate-200">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Complaint ID</TableHead>
                        <TableHead>District</TableHead>
                        <TableHead>Category</TableHead>
                        <TableHead>Amount (INR)</TableHead>
                        <TableHead>Crime Additional Information</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {previewData.preview_rows.map((row) => (
                        <TableRow key={row.complaint_ref}>
                          <TableCell className="font-mono font-semibold text-blue-800">
                            {row.complaint_ref}
                          </TableCell>
                          <TableCell>{row.district}</TableCell>
                          <TableCell>{row.category_reported}</TableCell>
                          <TableCell>
                            {row.amount_lost != null
                              ? row.amount_lost.toLocaleString("en-IN")
                              : "—"}
                          </TableCell>
                          <TableCell className="max-w-md truncate">
                            {row.crime_additional_info}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              ) : null}
            </div>
          ) : null}
        </CardContent>
      </Card>

      {/* Extraction Progress & Results Banner */}
      {analyzeMutation.isPending ? (
        <div
          role="status"
          className="flex items-center gap-3 rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-xs text-blue-900"
        >
          <Loader2 className="h-4 w-4 animate-spin text-blue-700" />
          <span>
            Running 3-layer AI-assisted extraction (Regex + English spaCy cleanup + Local Ollama JSON)...
          </span>
        </div>
      ) : null}

      {analyzeError ? (
        <ErrorState title="Indicator extraction failed" message={analyzeError} />
      ) : null}

      {analyzeResult ? (
        <div
          role="status"
          className={`rounded-lg border p-4 text-xs ${
            analyzeResult.fallback_used
              ? "border-amber-200 bg-amber-50 text-amber-950"
              : "border-emerald-200 bg-emerald-50 text-emerald-950"
          }`}
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="flex items-start gap-2.5">
              {analyzeResult.fallback_used ? (
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
              ) : (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
              )}
              <div>
                <p className="font-semibold">
                  Extraction job {analyzeResult.job_id}: analyzed {analyzeResult.analyzed_count}{" "}
                  complaint(s), extracted {analyzeResult.total_indicators} indicators.
                </p>
                {analyzeResult.fallback_used ? (
                  <p className="mt-0.5 text-amber-900">
                    Regex-only fallback active ({analyzeResult.fallback_reason ?? "Ollama unreachable"}). Tamil & mixed-language narratives were processed via regex patterns.
                  </p>
                ) : null}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setAnalyzeResult(null)}
              className="rounded px-2 py-0.5 text-[11px] hover:bg-black/5"
            >
              Dismiss
            </button>
          </div>
          {Object.keys(analyzeResult.per_type_counts ?? {}).length > 0 ? (
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {Object.entries(analyzeResult.per_type_counts ?? {}).map(([type, count]) => (
                <Badge key={type} variant="outline" className="bg-white/80">
                  {type}: {count}
                </Badge>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Complaints Table */}
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle>Ingested NCRP Complaints</CardTitle>
              <CardDescription>
                Select rows and click &ldquo;Analyse selected&rdquo;, or open any Complaint ID to inspect highlighted indicators.
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                size="sm"
                disabled={selectedIds.length === 0 || analyzeMutation.isPending}
                onClick={() =>
                  analyzeMutation.mutate({
                    complaint_ids: selectedIds,
                    analyze_all: false,
                  })
                }
              >
                <Sparkles className="h-3.5 w-3.5" />
                {analyzeMutation.isPending
                  ? "Analysing..."
                  : `Analyse selected (${selectedIds.length})`}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={total === 0 || analyzeMutation.isPending}
                onClick={() =>
                  analyzeMutation.mutate({
                    complaint_ids: [],
                    analyze_all: true,
                  })
                }
              >
                Analyse all ({total})
              </Button>
              {selectedIds.length > 0 ? (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setSelectedIds([])}
                >
                  Clear
                </Button>
              ) : null}
            </div>
          </div>

          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-4">
            <div className="relative sm:col-span-2">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
              <Input
                aria-label="Search complaints"
                placeholder="Search ID (e.g. TN-2026-001), domain, UPI, narrative..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(0);
                }}
                className="pl-8 text-xs"
              />
            </div>
            <select
              aria-label="Filter by district"
              value={district}
              onChange={(e) => {
                setDistrict(e.target.value);
                setPage(0);
              }}
              className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
            >
              <option value="">All TN Districts</option>
              {(complaintsQuery.data?.districts ?? []).map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(0);
              }}
              className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
            >
              <option value="">All Statuses</option>
              {(complaintsQuery.data?.statuses ?? []).map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>
          </div>
        </CardHeader>

        <CardContent className="p-0">
          {complaintsQuery.isLoading ? (
            <div className="p-5">
              <LoadingState label="Loading ingested complaints..." />
            </div>
          ) : complaintsQuery.isError ? (
            <div className="p-5">
              <ErrorState
                message={(complaintsQuery.error as Error).message}
                onRetry={() => complaintsQuery.refetch()}
              />
            </div>
          ) : items.length === 0 ? (
            <div className="p-5">
              <EmptyState
                title="No complaints match the current filter"
                description="Upload an NCRP CSV/XLSX file above, run the synthetic seed script, or clear your search filters."
              />
            </div>
          ) : (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-10">
                      <input
                        type="checkbox"
                        aria-label="Select all complaints on page"
                        checked={allOnPageSelected}
                        onChange={toggleAllOnPage}
                        className="h-3.5 w-3.5 rounded border-slate-300 text-blue-700"
                      />
                    </TableHead>
                    <TableHead>Complaint ID</TableHead>
                    <TableHead>District</TableHead>
                    <TableHead>Category</TableHead>
                    <TableHead>Amount (INR)</TableHead>
                    <TableHead>Indicators</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Crime Additional Information</TableHead>
                    <TableHead className="text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((item) => {
                    const checked = selectedIds.includes(item.id);
                    return (
                      <TableRow key={item.id} data-selected={checked}>
                        <TableCell>
                          <input
                            type="checkbox"
                            aria-label={`Select complaint ${item.complaint_ref}`}
                            checked={checked}
                            onChange={() => toggleRow(item.id)}
                            className="h-3.5 w-3.5 rounded border-slate-300 text-blue-700"
                          />
                        </TableCell>
                        <TableCell className="whitespace-nowrap font-mono font-semibold">
                          <Link
                            href={`/complaints/${item.id}`}
                            className="text-blue-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                          >
                            {item.complaint_ref}
                          </Link>
                        </TableCell>
                        <TableCell className="whitespace-nowrap">{item.district}</TableCell>
                        <TableCell>
                          <div className="font-medium text-slate-900">
                            {item.category_reported}
                          </div>
                          {item.sub_category ? (
                            <div className="text-[11px] text-slate-500">
                              {item.sub_category}
                            </div>
                          ) : null}
                        </TableCell>
                        <TableCell className="whitespace-nowrap font-mono">
                          {item.amount_lost != null
                            ? `₹${item.amount_lost.toLocaleString("en-IN")}`
                            : "—"}
                        </TableCell>
                        <TableCell className="whitespace-nowrap">
                          <Badge variant={item.indicator_count > 0 ? "info" : "secondary"}>
                            {item.indicator_count} found
                          </Badge>
                        </TableCell>
                        <TableCell className="whitespace-nowrap">
                          <StatusBadge status={item.status} />
                        </TableCell>
                        <TableCell className="max-w-md text-slate-700">
                          <p className="line-clamp-2">{item.crime_additional_info}</p>
                        </TableCell>
                        <TableCell className="whitespace-nowrap text-right">
                          <Link
                            href={`/complaints/${item.id}`}
                            className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-800 hover:bg-slate-50"
                          >
                            <span>Inspect</span>
                            <ExternalLink className="h-3 w-3" />
                          </Link>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>

              <div className="flex items-center justify-between border-t border-slate-200 bg-slate-50 px-4 py-2.5 text-xs text-slate-600">
                <span>
                  Showing {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, total)} of{" "}
                  {total}
                </span>
                <div className="flex items-center gap-1.5">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={page === 0}
                    onClick={() => setPage((p) => Math.max(0, p - 1))}
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                    Prev
                  </Button>
                  <span className="px-2">
                    Page {page + 1} / {totalPages}
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={page + 1 >= totalPages}
                    onClick={() => setPage((p) => p + 1)}
                  >
                    Next
                    <ChevronRight className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
