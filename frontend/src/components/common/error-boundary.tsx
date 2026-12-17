"use client";

import React from "react";
import { AlertTriangle, RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";

interface State {
  hasError: boolean;
  message: string;
}

export class DemoErrorBoundary extends React.Component<
  { children: React.ReactNode },
  State
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error): State {
    return {
      hasError: true,
      message: error?.message || "Unexpected client-side error",
    };
  }

  override componentDidCatch(error: Error) {
    // Keep error visible in dev/test logs
    console.error("DemoErrorBoundary caught:", error);
  }

  override render() {
    if (this.state.hasError) {
      return (
        <div
          role="alert"
          className="rounded-xl border border-rose-300 bg-rose-50 p-6 text-slate-900 shadow-sm"
        >
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-700" />
            <div className="space-y-2">
              <h2 className="text-sm font-bold text-rose-900">
                Something went wrong in this demo view, reload the page
              </h2>
              <p className="text-xs text-rose-800">{this.state.message}</p>
              <Button
                type="button"
                size="sm"
                onClick={() => window.location.reload()}
                className="bg-rose-700 text-white hover:bg-rose-800"
              >
                <RotateCw className="h-3.5 w-3.5" />
                Reload Page
              </Button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
