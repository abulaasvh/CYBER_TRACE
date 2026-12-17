"use client";

import React, { createContext, useContext, useState } from "react";
import { useRouter } from "next/navigation";
import { ChevronLeft, ChevronRight, Compass, X } from "lucide-react";
import { Button } from "@/components/ui/button";

export interface WalkthroughStep {
  title: string;
  route: string;
  description: string;
}

export const WALKTHROUGH_STEPS: WalkthroughStep[] = [
  {
    title: "1. Ingest NCRP Complaints",
    route: "/complaints",
    description:
      "Investigators upload NCRP-style CSV/XLSX exports (or load the 200-complaint synthetic TN batch). Try clicking 'Use sample file' or selecting TN-2026-001.",
  },
  {
    title: "2. Extract Cyber Indicators (TN-2026-001)",
    route: "/complaints/1",
    description:
      "CYBERTRACE normalizes obfuscated URLs, domains, phones, handles, and UPI IDs (invest-example.test and sample@upi) from mixed Tamil/English text with full provenance.",
  },
  {
    title: "3. Correlate Campaigns & Look-alikes",
    route: "/graph",
    description:
      "Shared payment IDs, domains, and infrastructure link isolated complaints across 8 TN districts into campaign clusters — labelled as investigative leads, never proof.",
  },
  {
    title: "4. Passive Website Investigation",
    route: "/investigation",
    description:
      "An isolated scanner captures screenshots, redirect chains, and DOM elements without submitting forms or downloading files. Click 'Verify Integrity' or 'Simulate Tampering'.",
  },
  {
    title: "5. Domain & Payment Red Flags",
    route: "/intelligence",
    description:
      "Domain age, SSL/DNS fixtures (marked Simulated fixture data), and 16 weighted payment red flags are evaluated alongside the fresh unlisted scam site fresh-crypto-bonus.test.",
  },
  {
    title: "6. Explainable Risk & Dual Classification",
    route: "/risk",
    description:
      "Transparent YAML rules score each site with per-flag weights and reasons. Unchecking a flag live-recomputes the verified score while keeping the AI score intact.",
  },
  {
    title: "7. Mandatory Human Verification",
    route: "/verify",
    description:
      "Analysts confirm or modify the classification with remarks, then switch Role in the header to Supervisor to approve notice generation.",
  },
  {
    title: "8. Evidence Vault, Timeline & Draft Notice",
    route: "/reports",
    description:
      "Verify the SHA-256 evidence hash chain, inspect Reported vs Captured timelines, export CSV/XLSX, and download the DRAFT Section 79(3)(b) notice PDF.",
  },
];

interface WalkthroughCtx {
  active: boolean;
  stepIndex: number;
  start: () => void;
  stop: () => void;
  next: () => void;
  prev: () => void;
}

const WalkthroughContext = createContext<WalkthroughCtx | null>(null);

export function WalkthroughProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [active, setActive] = useState(false);
  const [stepIndex, setStepIndex] = useState(0);

  const goTo = (idx: number) => {
    const clamped = Math.max(0, Math.min(WALKTHROUGH_STEPS.length - 1, idx));
    setStepIndex(clamped);
    router.push(WALKTHROUGH_STEPS[clamped].route);
  };

  return (
    <WalkthroughContext.Provider
      value={{
        active,
        stepIndex,
        start: () => {
          setActive(true);
          goTo(0);
        },
        stop: () => setActive(false),
        next: () => {
          if (stepIndex >= WALKTHROUGH_STEPS.length - 1) {
            setActive(false);
          } else {
            goTo(stepIndex + 1);
          }
        },
        prev: () => goTo(stepIndex - 1),
      }}
    >
      {children}
    </WalkthroughContext.Provider>
  );
}

export function useWalkthrough() {
  const ctx = useContext(WalkthroughContext);
  if (!ctx) {
    throw new Error("useWalkthrough must be used inside WalkthroughProvider");
  }
  return ctx;
}

export function GuidedWalkthroughPanel() {
  const { active, stepIndex, stop, next, prev } = useWalkthrough();
  if (!active) return null;

  const step = WALKTHROUGH_STEPS[stepIndex];

  return (
    <aside
      aria-label="Guided Demo Walkthrough"
      className="fixed bottom-4 right-4 z-50 w-[min(92vw,390px)] rounded-xl border-2 border-blue-600 bg-white p-4 shadow-xl"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-bold text-blue-800">
          <Compass className="h-4 w-4 shrink-0" />
          <span>
            Guided Demo · Step {stepIndex + 1} of {WALKTHROUGH_STEPS.length}
          </span>
        </div>
        <button
          type="button"
          onClick={stop}
          aria-label="Skip guided walkthrough"
          className="rounded p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
      <h2 className="mt-1.5 text-sm font-bold text-slate-900">{step.title}</h2>
      <p className="mt-1 text-xs leading-relaxed text-slate-600">
        {step.description}
      </p>
      <div className="mt-3 flex items-center justify-between gap-2">
        <div className="flex gap-1.5">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={prev}
            disabled={stepIndex === 0}
          >
            <ChevronLeft className="h-3.5 w-3.5" />
            Back
          </Button>
          <Button type="button" size="sm" onClick={next}>
            {stepIndex === WALKTHROUGH_STEPS.length - 1 ? "Finish" : "Next"}
            <ChevronRight className="h-3.5 w-3.5" />
          </Button>
        </div>
        <button
          type="button"
          onClick={stop}
          className="text-[11px] font-medium text-slate-500 hover:text-slate-800 underline"
        >
          Skip tour
        </button>
      </div>
    </aside>
  );
}
