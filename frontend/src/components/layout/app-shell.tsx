"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BookOpen,
  CheckSquare,
  Compass,
  FileSpreadsheet,
  FileText,
  Globe,
  Layers,
  Network,
  Scale,
  Settings,
  Shield,
  ShieldAlert,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useActor, type ActorRole } from "@/lib/actor";
import { IS_DEMO_MODE } from "@/lib/api/client";
import {
  GuidedWalkthroughPanel,
  useWalkthrough,
} from "@/components/layout/guided-walkthrough";
import { DemoErrorBoundary } from "@/components/common/error-boundary";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  moduleReady: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { href: "/", label: "0. Overview & Demo", icon: Compass, moduleReady: true },
  { href: "/complaints", label: "1. Upload & Complaints", icon: FileSpreadsheet, moduleReady: true },
  { href: "/complaints/1", label: "2. Complaint Detail", icon: FileText, moduleReady: true },
  { href: "/graph", label: "3. Correlation Graph", icon: Network, moduleReady: true },
  { href: "/campaigns", label: "3b. Campaigns & Lookalikes", icon: Layers, moduleReady: true },
  { href: "/investigation", label: "4. Site Investigation", icon: Globe, moduleReady: true },
  { href: "/intelligence", label: "5. Domain & Payments", icon: ShieldAlert, moduleReady: true },
  { href: "/risk", label: "6. Risk Assessment", icon: Scale, moduleReady: true },
  { href: "/records", label: "6b. Consolidated Records", icon: FileSpreadsheet, moduleReady: true },
  { href: "/verify", label: "7. Human Verification", icon: CheckSquare, moduleReady: true },
  { href: "/reports", label: "8. Evidence & Notices", icon: FileText, moduleReady: true },
  { href: "/how-it-works", label: "How It Works", icon: BookOpen, moduleReady: true },
  { href: "/admin", label: "9. Admin Rules", icon: Settings, moduleReady: false },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { actorName, actorRole, setActorName, setActorRole } = useActor();
  const { start } = useWalkthrough();

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <div className="border-b border-amber-300 bg-amber-50 px-4 py-1.5 text-center text-[11px] font-medium text-amber-950">
        Interactive demo using synthetic data. Outputs are recorded from the CYBERTRACE prototype. AI output is decision support; human verification is mandatory.
      </div>
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-md bg-blue-700 text-white">
              <Shield className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-bold tracking-tight text-slate-900">
                  CYBERTRACE
                </span>
                <span className="rounded bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-800 border border-blue-200">
                  TN Police Hackathon 2026
                </span>
              </div>
              <p className="text-xs text-slate-600">
                Agentic AI Cyber Patrolling & Digital Intelligence Platform (Team Traceforge)
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3 text-xs">
            <label className="flex items-center gap-1.5 text-slate-600">
              <span>Officer:</span>
              <input
                aria-label="Officer Name"
                value={actorName}
                onChange={(e) => setActorName(e.target.value)}
                className="h-8 w-36 rounded border border-slate-300 bg-white px-2 text-xs text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-600"
              />
            </label>
            <label className="flex items-center gap-1.5 text-slate-600">
              <span>Role:</span>
              <select
                aria-label="Actor Role"
                value={actorRole}
                onChange={(e) => setActorRole(e.target.value as ActorRole)}
                className="h-8 rounded border border-slate-300 bg-white px-2 text-xs font-medium text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-600"
              >
                <option value="analyst">Analyst</option>
                <option value="supervisor">Supervisor</option>
                <option value="admin">Admin</option>
              </select>
            </label>
            <span className="hidden rounded border border-emerald-200 bg-emerald-50 px-2 py-1 text-[11px] font-medium text-emerald-800 sm:inline-block">
              {IS_DEMO_MODE ? "Static Demo Mode" : "Local / Offline Mode"}
            </span>
            <button
              type="button"
              onClick={start}
              className="rounded border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-800 hover:bg-blue-100"
            >
              Guided Tour
            </button>
          </div>
        </div>
      </header>

      <div className="mx-auto grid max-w-[1440px] grid-cols-1 gap-6 px-4 py-5 sm:px-6 lg:grid-cols-[230px_1fr]">
        <aside aria-label="Primary Navigation" className="space-y-1">
          <nav className="rounded-lg border border-slate-200 bg-white p-2 shadow-sm">
            <p className="px-2.5 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Workflow Modules
            </p>
            <ul className="space-y-0.5">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const active =
                  item.href === "/"
                    ? pathname === "/"
                    : pathname === item.href ||
                      (item.href.startsWith("/complaints") &&
                        pathname.startsWith("/complaints"));
                if (!item.moduleReady) {
                  return (
                    <li key={item.href}>
                      <span
                        title="Scheduled in upcoming module"
                        className="flex items-center justify-between rounded-md px-2.5 py-2 text-xs text-slate-400 cursor-not-allowed"
                      >
                        <span className="flex items-center gap-2">
                          <Icon className="h-4 w-4" />
                          <span>{item.label}</span>
                        </span>
                        <span className="text-[10px] uppercase">Next</span>
                      </span>
                    </li>
                  );
                }
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      className={cn(
                        "flex items-center gap-2 rounded-md px-2.5 py-2 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600",
                        active
                          ? "bg-blue-50 text-blue-800 border border-blue-200"
                          : "text-slate-700 hover:bg-slate-100"
                      )}
                    >
                      <Icon className="h-4 w-4" />
                      <span>{item.label}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>

          <div className="rounded-lg border border-slate-200 bg-white p-3 text-[11px] text-slate-600 shadow-sm">
            <p className="font-semibold text-slate-800">Operational Guardrails</p>
            <ul className="mt-1.5 list-disc space-y-1 pl-4">
              <li>Passive analysis only</li>
              <li>Synthetic data & local test sites</li>
              <li>AI outputs are recommendations</li>
              <li>Human verification mandatory</li>
            </ul>
          </div>
        </aside>

        <main className="min-w-0">
          <DemoErrorBoundary>{children}</DemoErrorBoundary>
        </main>
      </div>
      <GuidedWalkthroughPanel />
    </div>
  );
}
