"use client";

import React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Info, Layers, Network, RefreshCw, ShieldAlert } from "lucide-react";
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

export default function CampaignsPage() {
  const { actorName, actorRole } = useActor();
  const queryClient = useQueryClient();

  const campaignsQuery = useQuery({
    queryKey: ["campaigns"],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/campaigns");
      if (error || !data) throw new Error("Failed to load campaigns.");
      return data;
    },
  });

  const lookalikesQuery = useQuery({
    queryKey: ["lookalikes"],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/lookalikes");
      if (error || !data) throw new Error("Failed to load look-alike domains.");
      return data;
    },
  });

  const correlateMutation = useMutation({
    mutationFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.POST("/correlate");
      if (error || !data) throw new Error("Failed to recompute campaigns.");
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      queryClient.invalidateQueries({ queryKey: ["lookalikes"] });
      queryClient.invalidateQueries({ queryKey: ["graph"] });
    },
  });

  const campaigns = campaignsQuery.data?.items ?? [];
  const lookalikes = lookalikesQuery.data?.items ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Discovered Campaign Clusters & Look-alike Domains
          </h1>
          <p className="text-xs text-slate-600">
            Weighted NetworkX connected components grouped by shared payment IDs, domains, look-alikes, phones, and social handles.
          </p>
        </div>
        <Button
          type="button"
          size="sm"
          onClick={() => correlateMutation.mutate()}
          disabled={correlateMutation.isPending}
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${correlateMutation.isPending ? "animate-spin" : ""}`}
          />
          {correlateMutation.isPending ? "Refreshing..." : "Refresh Clusters"}
        </Button>
      </div>

      <div className="flex items-start gap-2.5 rounded-lg border border-blue-200 bg-blue-50/80 px-4 py-3 text-xs text-slate-800">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
        <p>
          Campaign clusters represent <strong>possible investigative relationships requiring human verification</strong> and never assert guilt of any individual.
        </p>
      </div>

      {/* Campaigns List */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-blue-700" />
            <span>Campaign Clusters ({campaigns.length})</span>
          </CardTitle>
          <CardDescription>
            Each cluster shows member complaints, Tamil Nadu districts involved, shared indicators, and clustering rationale.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {campaignsQuery.isLoading ? (
            <LoadingState label="Loading campaign clusters..." />
          ) : campaignsQuery.isError ? (
            <ErrorState
              message={(campaignsQuery.error as Error).message}
              onRetry={() => campaignsQuery.refetch()}
            />
          ) : campaigns.length === 0 ? (
            <EmptyState
              title="No campaigns discovered yet"
              description="Run indicator extraction on complaints and click 'Refresh Clusters' to discover correlated campaigns."
            />
          ) : (
            <div className="space-y-4">
              {campaigns.map((camp) => (
                <div
                  key={camp.id}
                  className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-sm font-bold text-slate-900">
                          {camp.name}
                        </span>
                        <Badge variant="info">
                          {camp.complaint_count} Complaints
                        </Badge>
                        <Badge variant="outline">
                          {camp.indicator_count} Shared Indicators
                        </Badge>
                        <Badge variant="secondary">
                          Cluster Weight: {camp.cluster_score}
                        </Badge>
                      </div>
                      <p className="text-xs text-slate-700">{camp.summary}</p>
                    </div>

                    <Link
                      href={`/graph?campaign_id=${camp.id}`}
                      className="inline-flex items-center gap-1.5 rounded-md bg-blue-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-800"
                    >
                      <Network className="h-3.5 w-3.5" />
                      View in graph
                    </Link>
                  </div>

                  <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[11px]">
                    <span className="font-semibold text-slate-600">Districts:</span>
                    {(camp.districts ?? []).map((d) => (
                      <Badge key={d} variant="secondary">
                        {d}
                      </Badge>
                    ))}
                  </div>

                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11px]">
                    <span className="font-semibold text-slate-600">
                      Shared Indicators:
                    </span>
                    {(camp.shared_indicators ?? []).map((si) => (
                      <Badge
                        key={`${si.indicator_type}-${si.normalized_value}`}
                        variant="outline"
                        className="font-mono"
                      >
                        {si.indicator_type}: {si.normalized_value} ({si.complaint_count})
                      </Badge>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Look-alike Domains Table */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-orange-600" />
            <span>Detected Look-alike Domains ({lookalikes.length})</span>
          </CardTitle>
          <CardDescription>
            Extracted domains compared against local reported/blacklisted domains and protected brands (Levenshtein, homoglyphs, TLD swaps, bait keywords).
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {lookalikesQuery.isLoading ? (
            <div className="p-5">
              <LoadingState label="Scanning extracted domains for look-alikes..." />
            </div>
          ) : lookalikesQuery.isError ? (
            <div className="p-5">
              <ErrorState
                message={(lookalikesQuery.error as Error).message}
                onRetry={() => lookalikesQuery.refetch()}
              />
            </div>
          ) : lookalikes.length === 0 ? (
            <div className="p-5">
              <EmptyState
                title="No look-alike matches found"
                description="Extract indicators from complaints to evaluate domains against protected brands and known domains."
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Suspect Domain</TableHead>
                  <TableHead>Mimicked Target</TableHead>
                  <TableHead>Source / Status</TableHead>
                  <TableHead>Similarity</TableHead>
                  <TableHead>Techniques</TableHead>
                  <TableHead>Complaints</TableHead>
                  <TableHead>Reason</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {lookalikes.map((lk, idx) => (
                  <TableRow key={`${lk.suspect_domain}-${lk.target_domain}-${idx}`}>
                    <TableCell className="font-mono font-semibold text-orange-800">
                      {lk.suspect_domain}
                    </TableCell>
                    <TableCell className="font-mono text-slate-900">
                      {lk.target_domain}
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={lk.brand_or_status} />
                    </TableCell>
                    <TableCell className="font-mono font-semibold">
                      {Math.round(lk.similarity_score * 100)}%
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1">
                        {lk.techniques.map((t) => (
                          <Badge key={t} variant="secondary">
                            {t}
                          </Badge>
                        ))}
                      </div>
                    </TableCell>
                    <TableCell className="font-mono">{lk.complaint_count}</TableCell>
                    <TableCell className="text-slate-700">{lk.reason}</TableCell>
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
