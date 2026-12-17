"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Clock,
  CreditCard,
  Globe,
  Info,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import { getApiClient } from "@/lib/api/client";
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
  ErrorState,
  LoadingState,
  StatusBadge,
} from "@/components/common/state-views";

export function DomainIntelPanel({ domain }: { domain: string }) {
  const { actorName, actorRole } = useActor();
  const queryClient = useQueryClient();

  const intelQuery = useQuery({
    queryKey: ["domain-intel", domain],
    enabled: Boolean(domain),
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/domains/{domain}/intel", {
        params: { path: { domain } },
      });
      if (error || !data) throw new Error("Failed to fetch domain intelligence.");
      return data;
    },
  });

  const blacklistQuery = useQuery({
    queryKey: ["domain-blacklist", domain],
    enabled: Boolean(domain),
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/domains/{domain}/blacklist", {
        params: { path: { domain } },
      });
      if (error || !data) throw new Error("Failed to check blacklist sources.");
      return data;
    },
  });

  const refreshMutation = useMutation({
    mutationFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error, response } = await api.POST(
        "/domains/{domain}/refresh-intel",
        {
          params: { path: { domain } },
        }
      );
      if (error || !data) {
        const msg =
          typeof (error as { detail?: string })?.detail === "string"
            ? (error as { detail?: string }).detail
            : `Refresh failed (${response?.status ?? "error"})`;
        throw new Error(msg);
      }
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["domain-intel", domain] });
      queryClient.invalidateQueries({ queryKey: ["domain-blacklist", domain] });
    },
  });

  if (!domain) return null;

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2">
              <Globe className="h-4 w-4 text-blue-700" />
              <span className="font-mono">{domain}</span>
              {intelQuery.data?.is_simulated ? (
                <Badge variant="warning">
                  {intelQuery.data.simulated_label ?? "Simulated fixture data"}
                </Badge>
              ) : null}
              {intelQuery.data?.is_newly_registered ? (
                <Badge variant="critical">
                  Newly registered ({intelQuery.data.domain_age_days}d)
                </Badge>
              ) : null}
            </CardTitle>
            <CardDescription>
              RDAP, DNS, ASN/Hosting, SSL certificate, blacklist indicator, and DNS/IP history
            </CardDescription>
          </div>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={refreshMutation.isPending}
            onClick={() => refreshMutation.mutate()}
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${refreshMutation.isPending ? "animate-spin" : ""}`}
            />
            Refresh Intel
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-4 text-xs">
        {refreshMutation.isError ? (
          <ErrorState
            title="Refresh blocked or failed"
            message={(refreshMutation.error as Error).message}
          />
        ) : null}

        {intelQuery.isLoading || blacklistQuery.isLoading ? (
          <LoadingState label={`Loading intelligence for ${domain}...`} />
        ) : intelQuery.isError ? (
          <ErrorState
            message={(intelQuery.error as Error).message}
            onRetry={() => intelQuery.refetch()}
          />
        ) : intelQuery.data ? (
          <>
            {/* Blacklist Indicator Card */}
            {blacklistQuery.data ? (
              <div className="rounded-md border border-slate-200 bg-slate-50 p-3 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <ShieldAlert className="h-4 w-4 text-slate-700" />
                    <span className="font-semibold text-slate-900">
                      Blacklist Status:
                    </span>
                    <StatusBadge status={blacklistQuery.data.status} />
                  </div>
                  <Badge variant="outline">
                    Reliability: {blacklistQuery.data.reliability}
                  </Badge>
                </div>
                <p className="text-slate-700">
                  {blacklistQuery.data.category_or_reason}
                </p>
                <div className="flex flex-wrap gap-3 text-[11px] text-slate-600">
                  <span>Source: {blacklistQuery.data.source}</span>
                  <span>
                    Internal complaints:{" "}
                    <strong>
                      {blacklistQuery.data.previous_internal_complaint_count}
                    </strong>
                  </span>
                  {blacklistQuery.data.previous_action ? (
                    <span>Action: {blacklistQuery.data.previous_action}</span>
                  ) : null}
                </div>
                {(blacklistQuery.data.related_blacklisted_domains?.length ?? 0) > 0 ? (
                  <div className="flex flex-wrap items-center gap-1 text-[11px]">
                    <span className="text-slate-600">Related domains:</span>
                    {blacklistQuery.data.related_blacklisted_domains!.map((rd) => (
                      <Badge key={rd} variant="outline" className="font-mono">
                        {rd}
                      </Badge>
                    ))}
                  </div>
                ) : null}
                <p className="text-[11px] font-medium text-blue-800">
                  {blacklistQuery.data.indicator_notice}
                </p>
              </div>
            ) : null}

            {/* Registrar, DNS, Hosting, SSL Grid */}
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <div className="rounded-md border border-slate-200 bg-white p-3 space-y-1.5">
                <p className="font-semibold text-slate-900">Registration & Dates</p>
                <p>Registrar: {intelQuery.data.registrar ?? "—"}</p>
                <p>
                  Created: {intelQuery.data.created_date ?? "—"} (Age:{" "}
                  {intelQuery.data.domain_age_days != null
                    ? `${intelQuery.data.domain_age_days} days`
                    : "—"}
                  )
                </p>
                <p>Expiry: {intelQuery.data.expiry_date ?? "—"}</p>
                <p>EPP Status: {intelQuery.data.status ?? "—"}</p>
                <p>
                  Privacy Protected:{" "}
                  <Badge variant={intelQuery.data.privacy_protected ? "warning" : "secondary"}>
                    {intelQuery.data.privacy_protected ? "Yes (Masked)" : "No"}
                  </Badge>
                </p>
              </div>

              <div className="rounded-md border border-slate-200 bg-white p-3 space-y-1.5">
                <p className="font-semibold text-slate-900">
                  DNS, IP, Hosting & SSL
                </p>
                <p className="font-mono">
                  IP: {intelQuery.data.ip_address ?? "—"} ({intelQuery.data.asn ?? "—"})
                </p>
                <p>
                  Hosting: {intelQuery.data.hosting_provider ?? "—"}{" "}
                  {intelQuery.data.cdn_proxy ? (
                    <Badge variant="info">CDN / Proxy</Badge>
                  ) : null}
                </p>
                <p className="font-mono text-[11px]">
                  NS: {(intelQuery.data.nameservers ?? []).join(", ") || "—"}
                </p>
                <p className="font-mono text-[11px]">
                  MX: {(intelQuery.data.mx_records ?? []).join(", ") || "—"}
                </p>
                <p>
                  SSL: {intelQuery.data.ssl_issuer ?? "None"}{" "}
                  <Badge variant={intelQuery.data.ssl_valid ? "success" : "critical"}>
                    {intelQuery.data.ssl_valid ? "Valid" : "Invalid / Missing"}
                  </Badge>
                </p>
                {intelQuery.data.ssl_serial ? (
                  <p className="font-mono text-[11px] text-slate-500">
                    Serial: {intelQuery.data.ssl_serial}
                  </p>
                ) : null}
              </div>
            </div>

            {/* Historical DNS/IP Timeline */}
            <div>
              <p className="mb-1.5 flex items-center gap-1.5 font-semibold text-slate-800">
                <Clock className="h-3.5 w-3.5 text-slate-600" />
                <span>Historical DNS / IP Timeline ({intelQuery.data.history?.length ?? 0})</span>
              </p>
              {(intelQuery.data.history?.length ?? 0) === 0 ? (
                <p className="text-[11px] text-slate-500">
                  No historical DNS/IP change events recorded.
                </p>
              ) : (
                <div className="space-y-1.5">
                  {intelQuery.data.history!.map((h, i) => (
                    <div
                      key={i}
                      className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-slate-50 px-3 py-2 text-[11px]"
                    >
                      <div>
                        <span className="font-mono font-semibold text-slate-900">
                          {h.date}
                        </span>{" "}
                        — <span className="text-slate-700">{h.note}</span>
                      </div>
                      <span className="font-mono text-slate-600">
                        IP: {h.ip_address ?? "—"}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        ) : null}
      </CardContent>
    </Card>
  );
}

export function PaymentIntelPanel({ scanId }: { scanId: number }) {
  const { actorName, actorRole } = useActor();
  const [expandedFlags, setExpandedFlags] = useState<Record<string, boolean>>({});

  const paymentQuery = useQuery({
    queryKey: ["scan-payment", scanId],
    enabled: scanId > 0,
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/scans/{scan_id}/payment", {
        params: { path: { scan_id: scanId } },
      });
      if (error || !data) throw new Error("Failed to analyze payment intelligence.");
      return data;
    },
  });

  if (scanId <= 0) return null;

  const p = paymentQuery.data;
  const pct = p?.payment_risk_percentage ?? 0;
  const riskColor =
    pct >= 75
      ? "bg-red-600"
      : pct >= 50
      ? "bg-orange-500"
      : pct >= 25
      ? "bg-amber-500"
      : "bg-emerald-600";

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2">
              <CreditCard className="h-4 w-4 text-blue-700" />
              <span>Payment Intelligence & 16 Weighted Red Flags</span>
            </CardTitle>
            <CardDescription>
              Recommendation, requires verification — passive analysis of stored scan evidence only.
            </CardDescription>
          </div>
          {p ? (
            <Badge variant="outline">
              Verification: {p.verification_status}
            </Badge>
          ) : null}
        </div>
      </CardHeader>

      <CardContent className="space-y-4 text-xs">
        {paymentQuery.isLoading ? (
          <LoadingState label="Evaluating payment modes and 16 red flags..." />
        ) : paymentQuery.isError ? (
          <ErrorState
            message={(paymentQuery.error as Error).message}
            onRetry={() => paymentQuery.refetch()}
          />
        ) : p ? (
          <>
            {/* Risk Percentage Bar */}
            <div className="rounded-md border border-slate-200 bg-slate-50 p-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-900">
                  Weighted Payment Risk Score
                </span>
                <span className="font-mono text-sm font-bold text-slate-900">
                  {pct}% ({p.triggered_weight}/{p.applicable_weight} weight ·{" "}
                  {p.number_of_red_flags} flag(s))
                </span>
              </div>
              <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
                <div
                  className={`h-full transition-all ${riskColor}`}
                  style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                />
              </div>
              <p className="text-[11px] text-slate-700">{p.explanation}</p>
            </div>

            {/* Structured Payment Fields Table */}
            <dl className="grid grid-cols-1 gap-2 rounded-md border border-slate-200 bg-white p-3 sm:grid-cols-2">
              <div>
                <dt className="text-[11px] text-slate-500">Payment Mode(s)</dt>
                <dd className="mt-0.5 flex flex-wrap gap-1">
                  {(p.payment_modes?.length ?? 0) > 0 ? (
                    p.payment_modes!.map((m) => (
                      <Badge key={m} variant="info">
                        {m}
                      </Badge>
                    ))
                  ) : (
                    <span className="text-slate-500">None detected</span>
                  )}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-slate-500">
                  Gateway & Gateway Domain
                </dt>
                <dd className="font-mono text-slate-900">
                  {p.gateway_identified ?? "None identified"}{" "}
                  {p.gateway_domain ? `(${p.gateway_domain})` : ""}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-slate-500">UPI IDs Detected</dt>
                <dd className="font-mono font-semibold text-slate-900">
                  {(p.upi_ids?.length ?? 0) > 0 ? p.upi_ids!.join(", ") : "—"}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-slate-500">
                  Beneficiary Visible / QR Beneficiary
                </dt>
                <dd className="text-slate-900">
                  {p.beneficiary_visible ? "Yes" : "No"} (QR:{" "}
                  {p.qr_beneficiary_visible ? "Yes" : "No"})
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-slate-500">
                  Anonymous / Suspicious Payment Indicator
                </dt>
                <dd className="flex flex-wrap gap-1.5 mt-0.5">
                  <Badge variant={p.anonymous_payment_indicator ? "warning" : "secondary"}>
                    Anonymous: {p.anonymous_payment_indicator ? "Yes" : "No"}
                  </Badge>
                  <Badge variant={p.suspicious_payment_indicator ? "critical" : "success"}>
                    Suspicious: {p.suspicious_payment_indicator ? "Yes" : "No"}
                  </Badge>
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-slate-500">
                  Illegal / Unauthorised Gateway Indicator
                </dt>
                <dd className="mt-0.5">
                  <Badge
                    variant={
                      p.illegal_gateway_indicator === "No" ? "secondary" : "high"
                    }
                  >
                    {p.illegal_gateway_indicator}
                  </Badge>
                </dd>
              </div>
            </dl>

            {/* Red Flags List with Expandable Reasons */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <p className="font-semibold text-slate-800">
                  Payment Red Flags ({p.number_of_red_flags} / {p.red_flags?.length ?? 16} triggered)
                </p>
                <span className="inline-flex items-center gap-1 text-[11px] text-blue-800">
                  <Info className="h-3 w-3" />
                  Recommendation, requires verification
                </span>
              </div>

              <div className="space-y-1.5">
                {(p.red_flags ?? []).map((rf) => {
                  const open = Boolean(expandedFlags[rf.id]);
                  return (
                    <div
                      key={rf.id}
                      className={`rounded border px-3 py-2 ${
                        rf.triggered
                          ? "border-orange-200 bg-orange-50/70"
                          : "border-slate-200 bg-white"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedFlags((prev) => ({
                            ...prev,
                            [rf.id]: !open,
                          }))
                        }
                        className="flex w-full items-center justify-between gap-2 text-left"
                      >
                        <div className="flex items-center gap-2">
                          {open ? (
                            <ChevronDown className="h-3.5 w-3.5 text-slate-500" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5 text-slate-500" />
                          )}
                          <span
                            className={`font-medium ${
                              rf.triggered ? "text-slate-900" : "text-slate-600"
                            }`}
                          >
                            {rf.name}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <Badge variant="outline">Wt: {rf.weight}</Badge>
                          <Badge
                            variant={
                              rf.triggered
                                ? "critical"
                                : rf.applicable
                                ? "secondary"
                                : "outline"
                            }
                          >
                            {rf.triggered
                              ? "Triggered"
                              : rf.applicable
                              ? "Clear"
                              : "N/A"}
                          </Badge>
                        </div>
                      </button>
                      {open ? (
                        <div className="mt-2 border-t border-slate-200/70 pt-2 pl-5 text-[11px] text-slate-700 space-y-1">
                          <p>
                            <strong>Reason:</strong> {rf.reason}
                          </p>
                          <p className="text-slate-500">
                            Rule ({rf.id}): {rf.description}
                          </p>
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </div>
          </>
        ) : null}
      </CardContent>
    </Card>
  );
}
