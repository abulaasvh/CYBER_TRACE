"use client";

import React from "react";
import { AlertCircle, Inbox, Loader2 } from "lucide-react";
import { Badge, type BadgeProps } from "@/components/ui/badge";

export function LoadingState({ label = "Loading records..." }: { label?: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex flex-col items-center justify-center rounded-lg border border-dashed border-slate-200 bg-white py-12 text-slate-600"
    >
      <Loader2 className="mb-2 h-6 w-6 animate-spin text-blue-700" />
      <p className="text-sm font-medium">{label}</p>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-slate-200 bg-white px-6 py-12 text-center">
      <Inbox className="mb-3 h-8 w-8 text-slate-400" />
      <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-slate-600">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  title = "Unable to load data",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-red-900"
    >
      <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-700" />
      <div className="flex-1 text-xs">
        <p className="font-semibold">{title}</p>
        <p className="mt-0.5 text-red-800">{message}</p>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="rounded border border-red-300 bg-white px-2.5 py-1 text-xs font-medium text-red-800 hover:bg-red-100"
        >
          Retry
        </button>
      ) : null}
    </div>
  );
}

const STATUS_BADGE_MAP: Record<string, BadgeProps["variant"]> = {
  New: "info",
  "Previously Reported": "warning",
  Blacklisted: "critical",
  "Under Monitoring": "high",
  Actioned: "success",
  "Previously Actioned": "success",
  Benign: "secondary",
  "Whitelisted/Benign": "secondary",
  Analyzed: "info",
  Verified: "success",
  "Confirmed Blacklisted": "critical",
  Reported: "warning",
  Suspected: "high",
  "Not Found": "secondary",
  Unknown: "outline",
};

export function StatusBadge({ status }: { status: string }) {
  const variant = STATUS_BADGE_MAP[status] ?? "outline";
  return <Badge variant={variant}>{status}</Badge>;
}
