"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Layers, Network, Search, ShieldAlert } from "lucide-react";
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
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/common/state-views";
import {
  DomainIntelPanel,
  PaymentIntelPanel,
} from "@/components/intelligence/intel-panels";

const DOMAIN_PRESETS = [
  "invest-example.test",
  "invest-examples.test",
  "icici-verify-secure.test",
  "quickjobs-hiring.test",
  "mega-deals-shop.test",
  "shortlink.test",
  "protected-site.test",
  "slow-site.test",
  "city-library.test",
  "fresh-crypto-bonus.test",
  "new-bakery-orders.test",
  "expired-site.test",
  "nonexistent-site.test",
];

export default function DomainAndPaymentsPage() {
  const { actorName, actorRole } = useActor();
  const [domainInput, setDomainInput] = useState("invest-example.test");
  const [activeDomain, setActiveDomain] = useState("invest-example.test");
  const [selectedScanId, setSelectedScanId] = useState<number>(0);

  const scansQuery = useQuery({
    queryKey: ["scans-for-payment"],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/scans", {
        params: { query: { outcome: "succeeded", limit: 50, offset: 0 } },
      });
      if (error || !data) throw new Error("Failed to fetch scans.");
      return data;
    },
  });

  const infraQuery = useQuery({
    queryKey: ["infrastructure-clusters"],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/infrastructure/clusters");
      if (error || !data) throw new Error("Failed to load infrastructure clusters.");
      return data;
    },
  });

  const scans = scansQuery.data?.items ?? [];
  const activeScanId = selectedScanId > 0 ? selectedScanId : scans[0]?.id ?? 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900">
          Domain, Blacklist, Payment & Infrastructure Intelligence
        </h1>
        <p className="text-xs text-slate-600">
          Inspect simulated/live domain intelligence, blacklist indicators, 16 weighted payment red flags, and shared hosting/SSL/NS clusters.
        </p>
      </div>

      {/* Domain Lookup Bar */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-blue-700" />
            <span>Domain Intelligence Lookup</span>
          </CardTitle>
          <CardDescription>
            Fixture mode active by default (all fixture fields carry &ldquo;Simulated fixture data&rdquo;).
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (domainInput.trim()) setActiveDomain(domainInput.trim());
            }}
            className="flex flex-wrap gap-2"
          >
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
              <Input
                aria-label="Domain to inspect"
                value={domainInput}
                onChange={(e) => setDomainInput(e.target.value)}
                placeholder="invest-example.test"
                className="pl-8 font-mono text-xs"
              />
            </div>
            <Button type="submit" size="sm">
              Inspect Domain
            </Button>
          </form>

          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="font-medium text-slate-600">Fixture sites:</span>
            {DOMAIN_PRESETS.map((dom) => (
              <button
                key={dom}
                type="button"
                onClick={() => {
                  setDomainInput(dom);
                  setActiveDomain(dom);
                }}
                className={`rounded border px-2 py-0.5 font-mono ${
                  activeDomain === dom
                    ? "border-blue-600 bg-blue-50 text-blue-800 font-semibold"
                    : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
                }`}
              >
                {dom}
              </button>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Domain Intel & Payment Intel Split */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <DomainIntelPanel domain={activeDomain} />

        <div className="space-y-3">
          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-2 pt-4 text-xs">
              <label className="font-semibold text-slate-700">
                Select Scanned Site for Payment Red-Flag Analysis:
              </label>
              <select
                aria-label="Select scan for payment analysis"
                value={String(activeScanId)}
                onChange={(e) => setSelectedScanId(Number(e.target.value))}
                className="h-8 rounded border border-slate-300 bg-white px-2 font-mono text-xs text-slate-900"
              >
                {scans.length === 0 ? (
                  <option value="0">No completed scans yet</option>
                ) : (
                  scans.map((s) => (
                    <option key={s.id} value={String(s.id)}>
                      #{s.id} — {s.original_url}
                    </option>
                  ))
                )}
              </select>
            </CardContent>
          </Card>

          {activeScanId > 0 ? (
            <PaymentIntelPanel scanId={activeScanId} />
          ) : (
            <EmptyState
              title="No completed website scans available"
              description="Run a passive scan in Website Investigation first to evaluate payment modes and 16 red flags."
            />
          )}
        </div>
      </div>

      {/* Infrastructure Clusters (separate from Complaint Campaigns) */}
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle className="flex items-center gap-2">
                <Layers className="h-4 w-4 text-blue-700" />
                <span>
                  Infrastructure Clusters (
                  {infraQuery.data?.total_clusters ?? "—"})
                </span>
              </CardTitle>
              <CardDescription>
                Shared IP, nameserver, SSL certificate, registrar+creation pattern, and redirects (separate from complaint campaigns; CDN/shared hosting stoplisted).
              </CardDescription>
            </div>
            {infraQuery.data ? (
              <div className="flex flex-wrap gap-2 text-xs">
                <Badge variant="info">
                  +{infraQuery.data.additional_domains_linked} additional domain(s)
                </Badge>
                <Badge variant="outline">
                  +{infraQuery.data.additional_complaints_linked} additional complaint(s)
                </Badge>
              </div>
            ) : null}
          </div>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          {infraQuery.isLoading ? (
            <LoadingState label="Correlating domain infrastructure..." />
          ) : infraQuery.isError ? (
            <ErrorState
              message={(infraQuery.error as Error).message}
              onRetry={() => infraQuery.refetch()}
            />
          ) : (infraQuery.data?.clusters.length ?? 0) === 0 ? (
            <EmptyState
              title="No infrastructure clusters detected"
              description="Load domain intelligence or run website scans to discover shared infrastructure."
            />
          ) : (
            <>
              {(infraQuery.data!.stoplisted_cdn_skips?.length ?? 0) > 0 ? (
                <div className="rounded border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
                  <strong>CDN / Shared Hosting Stoplist Skips:</strong>{" "}
                  {infraQuery.data!.stoplisted_cdn_skips!.join(", ")}
                </div>
              ) : null}

              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {infraQuery.data!.clusters.map((cl) => (
                  <div
                    key={cl.id}
                    className="rounded-lg border border-slate-200 bg-white p-4 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-bold text-slate-900">
                          {cl.name}
                        </span>
                        <Badge variant="secondary">
                          {cl.domains?.length ?? 0} domains
                        </Badge>
                        <Badge variant="outline">
                          {cl.complaint_count} complaints
                        </Badge>
                      </div>
                      <Link
                        href={`/graph?campaign_id=${cl.id}`}
                        className="inline-flex items-center gap-1 rounded bg-blue-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-blue-800"
                      >
                        <Network className="h-3 w-3" />
                        View in graph
                      </Link>
                    </div>
                    <p className="text-slate-700">{cl.summary}</p>
                    <div className="flex flex-wrap gap-1">
                      {(cl.domains ?? []).map((d) => (
                        <Badge key={d} variant="outline" className="font-mono">
                          {d}
                        </Badge>
                      ))}
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {(cl.shared_reasons ?? []).map((r) => (
                        <Badge key={r} variant="info">
                          {r}
                        </Badge>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
