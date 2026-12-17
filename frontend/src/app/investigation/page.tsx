"use client";

import React, { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  Globe,
  Info,
  Loader2,
  Search,
  ShieldCheck,
  ShieldAlert,
} from "lucide-react";
import {
  getApiClient,
  getScreenshotUrl,
  IS_DEMO_MODE,
  type VerifyIntegrityResponse,
  type WebsiteScanOut,
} from "@/lib/api/client";
import { demoStore } from "@/lib/demo-store";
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
} from "@/components/common/state-views";
import {
  DomainIntelPanel,
  PaymentIntelPanel,
} from "@/components/intelligence/intel-panels";
import { RiskAssessmentPanelForScan } from "@/components/risk/risk-panel";

const TEST_SITE_PRESETS = [
  "http://invest-example.test",
  "http://shortlink.test",
  "http://icici-verify-secure.test",
  "http://quickjobs-hiring.test",
  "http://mega-deals-shop.test",
  "http://protected-site.test",
  "http://slow-site.test",
  "http://city-library.test",
  "http://fresh-crypto-bonus.test",
  "http://new-bakery-orders.test",
  "http://expired-site.test",
  "http://nonexistent-site.test",
];

function ScanStatusBadge({ scan }: { scan: WebsiteScanOut }) {
  if (!scan.failure_reason) {
    return (
      <Badge variant="success">
        HTTP {scan.http_status ?? 200} OK
      </Badge>
    );
  }
  const criticalReasons = new Set(["ssrf_blocked", "captcha_bot_protection", "access_denied"]);
  const variant = criticalReasons.has(scan.failure_reason) ? "critical" : "warning";
  return <Badge variant={variant}>{scan.failure_reason}</Badge>;
}

function InvestigationWorkspaceInner() {
  const searchParams = useSearchParams();
  const initialScanId = Number(searchParams.get("scan_id") ?? "0");

  const { actorName, actorRole } = useActor();
  const queryClient = useQueryClient();

  const [urlInput, setUrlInput] = useState("http://invest-example.test");
  const [outcomeFilter, setOutcomeFilter] = useState("");
  const [searchTerm, setSearchTerm] = useState("");
  const [selectedScanId, setSelectedScanId] = useState<number>(initialScanId);
  const [integrityResult, setIntegrityResult] =
    useState<VerifyIntegrityResponse | null>(null);

  useEffect(() => {
    if (initialScanId > 0) {
      setSelectedScanId(initialScanId);
    }
  }, [initialScanId]);

  const scansQuery = useQuery({
    queryKey: ["scans", outcomeFilter, searchTerm],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/scans", {
        params: {
          query: {
            outcome: outcomeFilter || undefined,
            search: searchTerm.trim() || undefined,
            limit: 100,
            offset: 0,
          },
        },
      });
      if (error || !data) throw new Error("Failed to fetch scans.");
      return data;
    },
  });

  const scans = scansQuery.data?.items ?? [];
  const activeScanId =
    selectedScanId > 0 ? selectedScanId : scans[0]?.id ?? 0;

  const scanDetailQuery = useQuery({
    queryKey: ["scan-detail", activeScanId],
    enabled: activeScanId > 0,
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/scans/{scan_id}", {
        params: { path: { scan_id: activeScanId } },
      });
      if (error || !data) throw new Error("Failed to fetch scan detail.");
      return data;
    },
  });

  const scanMutation = useMutation({
    mutationFn: async (targetUrl: string) => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.POST("/scan", {
        body: {
          urls: [targetUrl],
          complaint_ids: [],
          indicator_ids: [],
          scan_all_selected_indicators: false,
        },
      });
      if (error || !data) throw new Error("Scan execution failed.");
      return data;
    },
    onSuccess: (data) => {
      setIntegrityResult(null);
      if (data.scans[0]) {
        setSelectedScanId(data.scans[0].id);
      }
      queryClient.invalidateQueries({ queryKey: ["scans"] });
      queryClient.invalidateQueries({ queryKey: ["scan-detail"] });
    },
  });

  const verifyMutation = useMutation({
    mutationFn: async (scanId: number) => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.POST(
        "/scans/{scan_id}/verify-integrity",
        {
          params: { path: { scan_id: scanId } },
        }
      );
      if (error || !data) throw new Error("Integrity check failed.");
      return data;
    },
    onSuccess: (data) => {
      setIntegrityResult(data);
    },
  });

  const activeScan = scanDetailQuery.data;
  const activeHostname = React.useMemo(() => {
    if (!activeScan) return "";
    try {
      const u = new URL(activeScan.final_url || activeScan.original_url);
      return u.hostname.replace(/^www\./, "");
    } catch {
      return "";
    }
  }, [activeScan]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Passive Website Investigation & Evidence Capture
          </h1>
          <p className="text-xs text-slate-600">
            Isolated container Playwright inspection: captures screenshots, redirect chains, SHA-256 hashes, passive DOM elements, and failure diagnostics.
          </p>
        </div>
        <Badge variant="outline">
          Total Scans: {scansQuery.data?.total ?? "—"}
        </Badge>
      </div>

      {/* Passive & Guardrail Banner */}
      <div className="flex items-start gap-2.5 rounded-lg border border-blue-200 bg-blue-50/80 px-4 py-3 text-xs text-slate-800">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
        <p>
          <strong>Automated observation, requires verification:</strong> The scanner runs passively in an isolated container (no form submissions, no credential entry, downloads disabled, SSRF-protected). Observed DOM cues are leads only.
        </p>
      </div>

      {/* Scan Runner Card */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Globe className="h-4 w-4 text-blue-700" />
            <span>Run Passive Website Scan</span>
          </CardTitle>
          <CardDescription>
            Enter an allowlisted `.test` URL (or choose a synthetic test site preset below). Private IPs and external domains are blocked when allow_external_scan=false.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (urlInput.trim()) scanMutation.mutate(urlInput.trim());
            }}
            className="flex flex-wrap gap-2"
          >
            <Input
              aria-label="Target URL to scan"
              value={urlInput}
              onChange={(e) => setUrlInput(e.target.value)}
              placeholder="http://invest-example.test"
              className="flex-1 font-mono text-xs"
            />
            <Button
              type="submit"
              size="sm"
              disabled={!urlInput.trim() || scanMutation.isPending}
            >
              {scanMutation.isPending ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Scanning...
                </>
              ) : (
                "Scan Site Passively"
              )}
            </Button>
          </form>

          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="font-medium text-slate-600">Test site presets:</span>
            {TEST_SITE_PRESETS.map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => setUrlInput(preset)}
                className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-slate-700 hover:bg-slate-100"
              >
                {preset.replace("http://", "")}
              </button>
            ))}
          </div>

          {scanMutation.isError ? (
            <ErrorState
              title="Scan failed"
              message={(scanMutation.error as Error).message}
            />
          ) : null}
        </CardContent>
      </Card>

      {/* Scans List + Detail Split */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Scans List */}
        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle>Captured Scans</CardTitle>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
                <Input
                  aria-label="Filter scans by URL or title"
                  placeholder="Filter URL / title..."
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  className="h-8 pl-8 text-xs"
                />
              </div>
              <select
                aria-label="Filter scans by outcome"
                value={outcomeFilter}
                onChange={(e) => setOutcomeFilter(e.target.value)}
                className="h-8 rounded-md border border-slate-300 bg-white px-2 text-xs text-slate-800"
              >
                <option value="">All Outcomes</option>
                <option value="succeeded">Succeeded</option>
                <option value="failed">Failures / Blocked</option>
              </select>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {scansQuery.isLoading ? (
              <div className="p-4">
                <LoadingState label="Loading scan records..." />
              </div>
            ) : scansQuery.isError ? (
              <div className="p-4">
                <ErrorState
                  message={(scansQuery.error as Error).message}
                  onRetry={() => scansQuery.refetch()}
                />
              </div>
            ) : scans.length === 0 ? (
              <div className="p-4">
                <EmptyState
                  title="No website scans yet"
                  description="Run a passive scan above or click 'Scan this site' on any complaint indicator."
                />
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Target URL</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Time</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {scans.map((s) => (
                    <TableRow
                      key={s.id}
                      data-selected={s.id === activeScanId}
                      className="cursor-pointer"
                      onClick={() => {
                        setSelectedScanId(s.id);
                        setIntegrityResult(null);
                      }}
                    >
                      <TableCell>
                        <div className="font-mono text-xs font-semibold text-blue-800 break-all">
                          {s.original_url}
                        </div>
                        {s.complaint_ref ? (
                          <div className="text-[11px] text-slate-500">
                            {s.complaint_ref}
                          </div>
                        ) : null}
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        <ScanStatusBadge scan={s} />
                      </TableCell>
                      <TableCell className="whitespace-nowrap text-[11px] text-slate-500">
                        {new Date(s.scanned_at).toLocaleTimeString()}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        {/* Scan Detail View */}
        <Card className="lg:col-span-7">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>
                  {activeScan
                    ? `Scan #${activeScan.id} Evidence Report`
                    : "Scan Evidence Report"}
                </CardTitle>
                <CardDescription>
                  Automated observation, requires verification
                </CardDescription>
              </div>
              {activeScan ? <ScanStatusBadge scan={activeScan} /> : null}
            </div>
          </CardHeader>

          <CardContent className="space-y-4 text-xs">
            {activeScanId === 0 ? (
              <EmptyState
                title="Select a scan to inspect"
                description="Choose any scan from the list or start a new passive scan above."
              />
            ) : scanDetailQuery.isLoading ? (
              <LoadingState label="Loading scan report..." />
            ) : scanDetailQuery.isError ? (
              <ErrorState
                message={(scanDetailQuery.error as Error).message}
                onRetry={() => scanDetailQuery.refetch()}
              />
            ) : activeScan ? (
              <>
                {activeScan.failure_reason ? (
                  <div
                    role="alert"
                    className="flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50 p-3.5 text-amber-950"
                  >
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
                    <div>
                      <p className="font-semibold">
                        Failure Recorded: {activeScan.failure_reason}
                      </p>
                      <p className="mt-0.5 text-amber-900">
                        {activeScan.failure_detail ?? "Site could not be captured."}
                      </p>
                    </div>
                  </div>
                ) : null}

                {/* URL, Protocol, Timestamp */}
                <dl className="grid grid-cols-1 gap-2 rounded-md border border-slate-200 bg-slate-50 p-3 sm:grid-cols-2">
                  <div>
                    <dt className="text-[11px] text-slate-500">Original URL</dt>
                    <dd className="break-all font-mono font-semibold text-slate-900">
                      {activeScan.original_url}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11px] text-slate-500">Final URL</dt>
                    <dd className="break-all font-mono font-semibold text-slate-900">
                      {activeScan.final_url ?? "—"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11px] text-slate-500">
                      Protocol / HTTP Status
                    </dt>
                    <dd className="font-mono text-slate-800">
                      {activeScan.protocol.toUpperCase()} ·{" "}
                      {activeScan.http_status ?? "No HTTP status"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11px] text-slate-500">
                      Access Timestamp (UTC)
                    </dt>
                    <dd className="font-mono text-slate-800">
                      {new Date(activeScan.scanned_at).toISOString()}
                    </dd>
                  </div>
                  {activeScan.complaint_id ? (
                    <div className="sm:col-span-2">
                      <Link
                        href={`/complaints/${activeScan.complaint_id}`}
                        className="inline-flex items-center gap-1 font-medium text-blue-700 hover:underline"
                      >
                        Linked Complaint: {activeScan.complaint_ref}{" "}
                        <ExternalLink className="h-3 w-3" />
                      </Link>
                    </div>
                  ) : null}
                </dl>

                {/* Redirect Chain */}
                {(activeScan.redirect_chain?.length ?? 0) > 0 ? (
                  <div>
                    <p className="mb-1.5 font-semibold text-slate-800">
                      Redirect Chain ({activeScan.redirect_chain!.length} hop(s))
                    </p>
                    <div className="flex flex-wrap items-center gap-1.5 rounded border border-slate-200 bg-white p-2.5">
                      {activeScan.redirect_chain!.map((hop, idx) => (
                        <React.Fragment key={idx}>
                          {idx > 0 ? (
                            <ArrowRight className="h-3.5 w-3.5 text-slate-400" />
                          ) : null}
                          <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-800">
                            [{String(hop.status ?? "?")}] {String(hop.url ?? "")}
                          </span>
                        </React.Fragment>
                      ))}
                    </div>
                  </div>
                ) : null}

                {/* Evidence SHA-256 & Integrity Verification */}
                <div className="rounded-md border border-slate-200 bg-white p-3 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="font-semibold text-slate-800">
                        Evidence SHA-256 Integrity
                      </p>
                      <p className="break-all font-mono text-[11px] text-slate-600">
                        Screenshot SHA-256: {activeScan.screenshot_sha256 ?? "N/A"}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {IS_DEMO_MODE && activeScan.has_screenshot ? (
                        <Button
                          type="button"
                          size="sm"
                          variant={demoStore.isScanTampered(activeScan.id) ? "destructive" : "outline"}
                          onClick={() => {
                            demoStore.toggleTamperScan(activeScan.id);
                            verifyMutation.mutate(activeScan.id);
                          }}
                        >
                          {demoStore.isScanTampered(activeScan.id)
                            ? "Restore Original Bytes"
                            : "Simulate Tampering"}
                        </Button>
                      ) : null}
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={verifyMutation.isPending}
                        onClick={() => verifyMutation.mutate(activeScan.id)}
                      >
                        <ShieldCheck className="h-3.5 w-3.5 text-blue-700" />
                        {verifyMutation.isPending
                          ? "Checking..."
                          : "Verify Integrity"}
                      </Button>
                    </div>
                  </div>

                  {integrityResult &&
                  integrityResult.scan_id === activeScan.id ? (
                    <div
                      role="status"
                      className={`flex items-center gap-2 rounded border p-2 text-[11px] ${
                        integrityResult.overall_status === "verified"
                          ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                          : "border-red-200 bg-red-50 text-red-900"
                      }`}
                    >
                      {integrityResult.overall_status === "verified" ? (
                        <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" />
                      ) : (
                        <ShieldAlert className="h-4 w-4 shrink-0 text-red-700" />
                      )}
                      <span>
                        {integrityResult.overall_status === "verified"
                          ? "Integrity verified — stored screenshot and HTML hashes match."
                          : `Integrity alert (${integrityResult.overall_status}) — artifact hash mismatch or missing file.`}
                      </span>
                    </div>
                  ) : null}
                </div>

                {/* Screenshot */}
                {activeScan.has_screenshot ? (
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between">
                      <p className="font-semibold text-slate-800">
                        Full-Page Screenshot (Read-Only)
                      </p>
                      <a
                        href={getScreenshotUrl(activeScan.id)}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] text-blue-700 hover:underline"
                      >
                        Open PNG <ExternalLink className="h-3 w-3" />
                      </a>
                    </div>
                    <div className="overflow-hidden rounded-md border border-slate-300 bg-slate-100">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={getScreenshotUrl(activeScan.id)}
                        alt={`Screenshot of ${activeScan.original_url}`}
                        className="max-h-96 w-full object-contain object-top"
                      />
                    </div>
                  </div>
                ) : null}

                {/* Detected DOM Elements (Automated observation, requires verification) */}
                <div className="space-y-2 rounded-md border border-slate-200 bg-white p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-semibold text-slate-800">
                      Detected DOM Elements
                    </p>
                    <Badge variant="info">
                      Automated observation, requires verification
                    </Badge>
                  </div>

                  <div className="flex flex-wrap gap-1.5">
                    {Boolean(activeScan.login_elements?.detected) ? (
                      <Badge variant="warning">
                        Login Form ({String(activeScan.login_elements?.password_inputs ?? 0)} password input)
                      </Badge>
                    ) : null}
                    {Boolean(activeScan.registration_elements?.detected) ? (
                      <Badge variant="warning">Registration Form</Badge>
                    ) : null}
                    {Boolean(activeScan.payment_elements?.detected) ? (
                      <Badge variant="high">Payment Elements Detected</Badge>
                    ) : null}
                    {(
                      (activeScan.payment_elements?.upi_ids as string[] | undefined) ?? []
                    ).map((upi) => (
                      <Badge key={upi} variant="critical" className="font-mono">
                        UPI: {upi}
                      </Badge>
                    ))}
                    {(
                      (activeScan.payment_elements?.qr_images as string[] | undefined) ?? []
                    ).length > 0 ? (
                      <Badge variant="high">QR Payment Image</Badge>
                    ) : null}
                    {(
                      (activeScan.payment_elements?.card_fields as string[] | undefined) ?? []
                    ).length > 0 ? (
                      <Badge variant="high">Card Input Fields</Badge>
                    ) : null}
                    {(
                      (activeScan.payment_elements?.gift_card_cues as string[] | undefined) ?? []
                    ).map((gc) => (
                      <Badge key={gc} variant="warning">
                        Gift Card Cue: {gc}
                      </Badge>
                    ))}
                    {(activeScan.suspicious_claims ?? []).map((cl, i) => (
                      <Badge key={i} variant="critical">
                        Claim: &ldquo;{String(cl.phrase ?? "")}&rdquo;
                      </Badge>
                    ))}
                    {!activeScan.login_elements?.detected &&
                    !activeScan.registration_elements?.detected &&
                    !activeScan.payment_elements?.detected &&
                    (activeScan.suspicious_claims?.length ?? 0) === 0 ? (
                      <Badge variant="secondary">
                        No suspicious login, payment, or claim indicators detected
                      </Badge>
                    ) : null}
                  </div>
                </div>

                {/* Extracted Text Snippet */}
                {activeScan.visible_text ? (
                  <div>
                    <p className="mb-1 font-semibold text-slate-800">
                      Extracted Page Title & Visible Text Snippet
                    </p>
                    <p className="mb-1 text-[11px] font-medium text-slate-700">
                      Title: {activeScan.page_title || "—"}
                    </p>
                    <pre className="max-h-44 overflow-auto whitespace-pre-wrap rounded border border-slate-200 bg-slate-50 p-3 text-[11px] text-slate-700">
                      {activeScan.visible_text}
                    </pre>
                  </div>
                ) : null}

                {/* Module 5 Domain & Payment Intelligence Panels inside Investigation Detail */}
                {activeHostname ? <DomainIntelPanel domain={activeHostname} /> : null}
                <PaymentIntelPanel scanId={activeScan.id} />
                <RiskAssessmentPanelForScan scanId={activeScan.id} />
              </>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function InvestigationPage() {
  return (
    <Suspense fallback={<LoadingState label="Loading site investigation..." />}>
      <InvestigationWorkspaceInner />
    </Suspense>
  );
}
