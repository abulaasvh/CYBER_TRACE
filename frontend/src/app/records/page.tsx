"use client";

import React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { FileSpreadsheet } from "lucide-react";
import { getApiClient } from "@/lib/api/client";
import { useActor } from "@/lib/actor";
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
import { RiskLevelBadge } from "@/components/risk/risk-panel";

export default function ConsolidatedRecordsPage() {
  const { actorName, actorRole } = useActor();

  const recordsQuery = useQuery({
    queryKey: ["records"],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/records");
      if (error || !data) throw new Error("Failed to load consolidated records.");
      return data;
    },
  });

  const rows = recordsQuery.data?.items ?? [];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900">
          Consolidated Investigative Records (Section C)
        </h1>
        <p className="text-xs text-slate-600">
          Unified view joining complaints, website scans, domain/blacklist intel, payment red flags, risk scores, AI confidence, verification status, and recommended actions.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <FileSpreadsheet className="h-4 w-4 text-blue-700" />
            <span>Consolidated Records ({rows.length})</span>
          </CardTitle>
          <CardDescription>
            Human verification remains Pending until reviewed by an investigator (Module 7).
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {recordsQuery.isLoading ? (
            <div className="p-5">
              <LoadingState label="Assembling consolidated records..." />
            </div>
          ) : recordsQuery.isError ? (
            <div className="p-5">
              <ErrorState
                message={(recordsQuery.error as Error).message}
                onRetry={() => recordsQuery.refetch()}
              />
            </div>
          ) : rows.length === 0 ? (
            <div className="p-5">
              <EmptyState
                title="No consolidated records yet"
                description="Run risk assessments on scanned sites in Module 6 to populate this table."
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Complaint</TableHead>
                  <TableHead>Domain / URL</TableHead>
                  <TableHead>Website Type</TableHead>
                  <TableHead>Blacklist</TableHead>
                  <TableHead>Age</TableHead>
                  <TableHead>Payment Mode</TableHead>
                  <TableHead>Flags (Pay/Web)</TableHead>
                  <TableHead>Risk %</TableHead>
                  <TableHead>Level</TableHead>
                  <TableHead>AI Conf</TableHead>
                  <TableHead>Verification</TableHead>
                  <TableHead>Action Rec.</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={r.assessment_id}>
                    <TableCell className="whitespace-nowrap font-mono">
                      {r.complaint_id ? (
                        <Link
                          href={`/complaints/${r.complaint_id}`}
                          className="text-blue-700 hover:underline"
                        >
                          {r.complaint_ref}
                        </Link>
                      ) : (
                        "—"
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-slate-900">
                      <div className="font-semibold">{r.domain ?? r.url}</div>
                      {r.final_url && r.final_url !== r.url ? (
                        <div className="text-[10px] text-slate-500">
                          → {r.final_url}
                        </div>
                      ) : null}
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      {r.website_type}
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      <StatusBadge status={r.blacklist_status} />
                    </TableCell>
                    <TableCell className="whitespace-nowrap font-mono">
                      {r.domain_age_days != null ? `${r.domain_age_days}d` : "—"}
                    </TableCell>
                    <TableCell>
                      {(r.payment_mode?.length ?? 0) > 0
                        ? r.payment_mode!.join(", ")
                        : "—"}
                    </TableCell>
                    <TableCell className="whitespace-nowrap font-mono">
                      {r.payment_red_flags} / {r.website_red_flags}
                    </TableCell>
                    <TableCell className="whitespace-nowrap font-mono font-bold">
                      {r.red_flag_percentage.toFixed(1)}%
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      <RiskLevelBadge level={r.risk_level} />
                    </TableCell>
                    <TableCell className="whitespace-nowrap font-mono">
                      {Math.round(r.ai_confidence * 100)}%
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      <Badge variant="outline">{r.human_verification}</Badge>
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      <Badge variant="secondary">{r.action_recommended}</Badge>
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
