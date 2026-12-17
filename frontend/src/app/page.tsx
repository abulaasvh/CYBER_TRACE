"use client";

import React from "react";
import Link from "next/link";
import {
  ArrowRight,
  BookOpen,
  Compass,
  Lock,
  Network,
  Scale,
  Shield,
  ShieldCheck,
  UserCheck,
} from "lucide-react";
import { useWalkthrough } from "@/components/layout/guided-walkthrough";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const KEY_IDEAS = [
  {
    icon: Scale,
    title: "Explainable Risk Scoring",
    desc: "Configurable YAML rules with per-flag weights, reasons, and evidence references — never a black-box score.",
  },
  {
    icon: Lock,
    title: "Tamper-Evident Evidence Integrity",
    desc: "Every screenshot and artifact is hashed with SHA-256 and chained so tampering is immediately detectable.",
  },
  {
    icon: Network,
    title: "Cross-District Campaign Correlation",
    desc: "Links shared payment IDs, domains, and infrastructure across Tamil Nadu districts as investigative leads.",
  },
  {
    icon: UserCheck,
    title: "Mandatory Human-in-the-Loop",
    desc: "AI outputs remain recommendations. Analyst verification and Supervisor approval gate all draft notices.",
  },
  {
    icon: Shield,
    title: "Passive & Isolated Scanning",
    desc: "Headless scanner runs in an isolated container with SSRF blocking, zero form submission, and zero downloads.",
  },
  {
    icon: ShieldCheck,
    title: "Fully Local & Offline-Capable",
    desc: "Designed for law-enforcement premises with local spaCy/Ollama models and zero external AI API calls.",
  },
];

export default function LandingPage() {
  const { start } = useWalkthrough();

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="inline-flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-800">
          TN Police Hackathon 2026 · Team Traceforge
        </div>
        <h1 className="mt-3 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
          CYBERTRACE — Agentic AI Cyber Patrolling & Digital Intelligence Platform
        </h1>
        <p className="mt-3 max-w-3xl text-sm leading-relaxed text-slate-700">
          Cybercrime units receive hundreds of NCRP complaint narratives every week containing
          obfuscated scam URLs, UPI handles, and rotating domains spread across districts.
          Manual triage cannot quickly connect linked campaigns, safely capture website evidence,
          or verify payment red flags before scam infrastructure disappears. CYBERTRACE automates
          indicator extraction, passive evidence capture, and explainable risk scoring while
          keeping investigators and supervisors in full legal control of every decision.
        </p>

        <div className="mt-5 flex flex-wrap items-center gap-3">
          <Button size="lg" onClick={start} className="bg-blue-700 hover:bg-blue-800 text-white">
            <Compass className="h-4 w-4" />
            Start Guided Demo (8 Steps)
          </Button>
          <Link href="/complaints">
            <Button size="lg" variant="outline">
              Open Complaint Workspace
              <ArrowRight className="h-4 w-4" />
            </Button>
          </Link>
          <Link href="/how-it-works">
            <Button size="lg" variant="ghost">
              <BookOpen className="h-4 w-4" />
              How It Works & Architecture
            </Button>
          </Link>
        </div>
      </section>

      <section>
        <h2 className="mb-3 text-sm font-bold uppercase tracking-wider text-slate-600">
          Core Design Principles
        </h2>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {KEY_IDEAS.map((item) => {
            const Icon = item.icon;
            return (
              <Card key={item.title} className="bg-white">
                <CardHeader className="pb-2">
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <Icon className="h-4 w-4 text-blue-700" />
                    <span>{item.title}</span>
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs leading-relaxed text-slate-600">
                  {item.desc}
                </CardContent>
              </Card>
            );
          })}
        </div>
      </section>
    </div>
  );
}
