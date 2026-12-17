"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Scale, Sparkles } from "lucide-react";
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
} from "@/components/common/state-views";
import {
  RiskAssessmentContent,
  RiskLevelBadge,
} from "@/components/risk/risk-panel";

export default function RiskAssessmentPage() {
  const { actorName, actorRole } = useActor();
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<number>(0);

  const assessmentsQuery = useQuery({
    queryKey: ["assessments"],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/assessments");
      if (error || !data) throw new Error("Failed to load risk assessments.");
      return data;
    },
  });

  const scansQuery = useQuery({
    queryKey: ["scans-for-assess"],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/scans", {
        params: { query: { limit: 100, offset: 0 } },
      });
      if (error || !data) throw new Error("Failed to load scans.");
      return data;
    },
  });

  const assessAllMutation = useMutation({
    mutationFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const scans = scansQuery.data?.items ?? [];
      // Deduplicate by original_url keeping latest scan per domain
      const seen = new Set<string>();
      const targets = scans.filter((s) => {
        if (seen.has(s.original_url)) return false;
        seen.add(s.original_url);
        return true;
      });
      for (const sc of targets) {
        await api.POST("/assess/{scan_id}", {
          params: { path: { scan_id: sc.id }, query: { use_llm: true } },
        });
      }
      return targets.length;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["assessments"] });
      queryClient.invalidateQueries({ queryKey: ["records"] });
    },
  });

  const items = assessmentsQuery.data?.items ?? [];
  const active =
    items.find((a) => a.id === selectedId) ?? items[0] ?? null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Risk Engine & Website Type Classification
          </h1>
          <p className="text-xs text-slate-600">
            YAML-configurable weighted risk scoring (21 rules) and dual deterministic + local Ollama website classification.
          </p>
        </div>
        <Button
          type="button"
          size="sm"
          disabled={
            assessAllMutation.isPending ||
            (scansQuery.data?.items.length ?? 0) === 0
          }
          onClick={() => assessAllMutation.mutate()}
        >
          <Sparkles className="h-3.5 w-3.5" />
          {assessAllMutation.isPending
            ? "Assessing scanned sites..."
            : "Assess All Scanned Sites"}
        </Button>
      </div>

      {assessAllMutation.isError ? (
        <ErrorState message={(assessAllMutation.error as Error).message} />
      ) : null}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Scale className="h-4 w-4 text-blue-700" />
              <span>Risk Assessments ({items.length})</span>
            </CardTitle>
            <CardDescription>
              Ordered by weighted red-flag percentage (highest first)
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            {assessmentsQuery.isLoading ? (
              <div className="p-4">
                <LoadingState label="Loading assessments..." />
              </div>
            ) : assessmentsQuery.isError ? (
              <div className="p-4">
                <ErrorState
                  message={(assessmentsQuery.error as Error).message}
                  onRetry={() => assessmentsQuery.refetch()}
                />
              </div>
            ) : items.length === 0 ? (
              <div className="p-4">
                <EmptyState
                  title="No risk assessments computed yet"
                  description="Click 'Assess All Scanned Sites' above or run assessment inside Website Investigation."
                />
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Domain</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Risk %</TableHead>
                    <TableHead>Level</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((a) => (
                    <TableRow
                      key={a.id}
                      data-selected={active?.id === a.id}
                      className="cursor-pointer"
                      onClick={() => setSelectedId(a.id)}
                    >
                      <TableCell className="font-mono font-semibold text-blue-800">
                        {a.domain ?? a.url}
                      </TableCell>
                      <TableCell>
                        <div className="text-[11px] font-medium text-slate-900">
                          {a.ai_website_type}
                        </div>
                        {a.llm_fallback_used ? (
                          <span className="text-[10px] text-amber-700">
                            Fallback
                          </span>
                        ) : null}
                      </TableCell>
                      <TableCell className="font-mono font-semibold">
                        {a.red_flag_percentage.toFixed(1)}%
                      </TableCell>
                      <TableCell>
                        <RiskLevelBadge level={a.risk_level} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-7">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <span className="font-mono">
                {active ? active.domain ?? active.url : "Assessment Detail"}
              </span>
              {active ? (
                <Badge variant="outline">
                  Verification: {active.verification_status}
                </Badge>
              ) : null}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {active ? (
              <RiskAssessmentContent assessment={active} />
            ) : (
              <EmptyState
                title="Select an assessment"
                description="Choose an evaluated site from the left table to inspect its risk gauge, classifier comparison, and rule breakdown."
              />
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
