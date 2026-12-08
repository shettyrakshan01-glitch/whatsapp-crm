"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, CalendarClock, CheckCircle2, Clock } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { apiFetch } from "@/lib/api";

export default function FollowupsPage() {
  const { user, refreshCounts } = useAuth();
  const [bucket, setBucket] = useState<"today" | "tomorrow" | "overdue" | "all">("today");
  const [items, setItems] = useState<any[]>([]);
  const [counts, setCounts] = useState({ today: 0, tomorrow: 0, overdue: 0, all: 0 });

  const load = useCallback(async () => {
    const res = await apiFetch(`/followups?bucket=${bucket}`);
    setItems(res.items || []);
    setCounts(res.counts || { today: 0, tomorrow: 0, overdue: 0, all: 0 });
  }, [bucket]);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  const markComplete = async (id: string) => {
    await apiFetch(`/followups/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status: "COMPLETED" }),
    });
    await Promise.all([load(), refreshCounts()]);
  };

  return (
    <AppShell onImportCompleted={load}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold">Follow-ups</h2>
            <p className="text-xs text-slate-500">
              Scheduled callbacks and missed-call follow-up tasks
            </p>
          </div>
          {counts.overdue > 0 && (
            <div className="px-3.5 py-2 rounded-xl bg-red-50 dark:bg-red-950/60 border border-red-200 dark:border-red-900 text-red-700 dark:text-red-300 text-xs font-semibold flex items-center gap-2">
              <AlertTriangle className="w-4 h-4" /> {counts.overdue} overdue follow-up(s) need attention
            </div>
          )}
        </div>

        <div className="flex gap-2">
          {[
            ["today", `Today (${counts.today})`],
            ["tomorrow", `Tomorrow (${counts.tomorrow})`],
            ["overdue", `Overdue (${counts.overdue})`],
            ["all", `All Pending (${counts.all})`],
          ].map(([key, label]) => (
            <button
              key={key}
              onClick={() => setBucket(key as any)}
              className={`px-4 py-2 rounded-xl text-xs font-semibold transition ${
                bucket === key
                  ? "bg-[#2563EB] text-white shadow-sm"
                  : "bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 dark:bg-slate-950 text-xs text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-3 text-left">Lead</th>
                <th className="px-4 py-3 text-left">Phone</th>
                <th className="px-4 py-3 text-left">Assigned Agent</th>
                <th className="px-4 py-3 text-left">Scheduled For</th>
                <th className="px-4 py-3 text-left">Note</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="p-8 text-center text-xs text-slate-500">
                    No follow-ups in this view.
                  </td>
                </tr>
              ) : (
                items.map((item) => (
                  <tr key={item.id} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                    <td className="px-4 py-3 font-semibold">
                      <Link href="/leads" className="text-[#2563EB] hover:underline">
                        {item.lead_name}
                      </Link>
                      <div className="text-[11px] text-slate-400">{item.lead_status}</div>
                    </td>
                    <td className="px-4 py-3 text-xs">{item.lead_phone}</td>
                    <td className="px-4 py-3 text-xs">{item.assigned_agent_name}</td>
                    <td className="px-4 py-3 text-xs">
                      <span
                        className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full font-semibold ${
                          item.is_overdue
                            ? "bg-red-100 text-red-700"
                            : "bg-blue-50 text-blue-700"
                        }`}
                      >
                        {item.is_overdue ? <Clock className="w-3 h-3" /> : <CalendarClock className="w-3 h-3" />}
                        {new Date(item.scheduled_at).toLocaleString()}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500 max-w-xs truncate">
                      {item.note || "—"}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        onClick={() => markComplete(item.id)}
                        className="px-3 py-1.5 rounded-xl bg-emerald-50 hover:bg-emerald-100 text-emerald-700 text-xs font-semibold inline-flex items-center gap-1"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" /> Complete
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
