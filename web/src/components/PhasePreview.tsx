"use client";

import React from "react";
import Link from "next/link";
import { ArrowRight, Layers } from "lucide-react";
import { AppShell } from "@/components/AppShell";

export function PhasePreview({
  title,
  phase,
  description,
}: {
  title: string;
  phase: number;
  description: string;
}) {
  return (
    <AppShell>
      <div className="max-w-xl mx-auto mt-12 bg-white dark:bg-slate-900 rounded-2xl p-8 border border-slate-200 dark:border-slate-800 shadow-sm text-center space-y-4">
        <div className="w-12 h-12 rounded-2xl bg-blue-50 dark:bg-blue-950 text-[#2563EB] flex items-center justify-center mx-auto">
          <Layers className="w-6 h-6" />
        </div>
        <span className="inline-block px-3 py-1 rounded-full bg-blue-100 text-[#2563EB] text-xs font-semibold">
          Scheduled for Phase {phase}
        </span>
        <h2 className="text-xl font-bold">{title}</h2>
        <p className="text-sm text-slate-500">{description}</p>
        <Link
          href="/leads"
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#2563EB] text-white text-xs font-semibold"
        >
          Back to Phase 1 Lead Workspace <ArrowRight className="w-3.5 h-3.5" />
        </Link>
      </div>
    </AppShell>
  );
}
