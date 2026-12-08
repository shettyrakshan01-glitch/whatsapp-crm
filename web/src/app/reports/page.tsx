"use client";

import React, { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { WeeklyBarChart } from "@/components/WeeklyBarChart";
import { apiFetch, downloadWithAuth } from "@/lib/api";

export default function ReportsPage() {
  const { user } = useAuth();
  const [tab, setTab] = useState<"performance" | "whatsapp">("performance");
  const [rows, setRows] = useState<any[]>([]);
  const [waData, setWaData] = useState<any>(null);
  const [agentFilter, setAgentFilter] = useState("");
  const [employees, setEmployees] = useState<any[]>([]);

  const load = async () => {
    const params = agentFilter ? `?agent_id=${agentFilter}` : "";
    const [rep, wa, emps] = await Promise.all([
      apiFetch(`/analytics/reports${params}`).catch(() => ({ items: [] })),
      apiFetch("/analytics/whatsapp?range=7d").catch(() => null),
      apiFetch("/employees").catch(() => []),
    ]);
    setRows(rep.items || []);
    setWaData(wa);
    setEmployees(emps);
  };

  useEffect(() => {
    if (user) load();
  }, [user, agentFilter]);

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold">Performance Reports & WhatsApp Analytics</h2>
            <p className="text-xs text-slate-500">
              Agent productivity, talk time, conversion rates, and WhatsApp delivery/read insights
            </p>
          </div>
          {tab === "performance" && (
            <div className="flex flex-wrap gap-2">
              <select
                value={agentFilter}
                onChange={(e) => setAgentFilter(e.target.value)}
                className="px-3 py-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs"
              >
                <option value="">All Employees</option>
                {employees.map((e) => (
                  <option key={e.id} value={e.id}>{e.full_name}</option>
                ))}
              </select>
              <button
                onClick={() => downloadWithAuth("/analytics/reports/export?format=xlsx", "performance.xlsx")}
                className="px-3 py-1.5 rounded-xl bg-[#2563EB] text-white text-xs font-semibold flex items-center gap-1"
              >
                <Download className="w-3.5 h-3.5" /> Excel
              </button>
              <button
                onClick={() => downloadWithAuth("/analytics/reports/export?format=csv", "performance.csv")}
                className="px-3 py-1.5 rounded-xl border border-slate-300 bg-white dark:bg-slate-900 text-xs font-semibold"
              >
                CSV
              </button>
              <button
                onClick={() => downloadWithAuth("/analytics/reports/export?format=pdf", "performance.pdf")}
                className="px-3 py-1.5 rounded-xl border border-slate-300 bg-white dark:bg-slate-900 text-xs font-semibold"
              >
                PDF
              </button>
            </div>
          )}
        </div>

        <div className="flex gap-2">
          <button
            onClick={() => setTab("performance")}
            className={`px-4 py-2 rounded-xl text-xs font-semibold ${
              tab === "performance" ? "bg-[#2563EB] text-white" : "bg-white dark:bg-slate-900 border border-slate-200"
            }`}
          >
            Employee Performance & Productivity
          </button>
          <button
            onClick={() => setTab("whatsapp")}
            className={`px-4 py-2 rounded-xl text-xs font-semibold ${
              tab === "whatsapp" ? "bg-[#2563EB] text-white" : "bg-white dark:bg-slate-900 border border-slate-200"
            }`}
          >
            WhatsApp Analytics
          </button>
        </div>

        {tab === "performance" ? (
          <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 dark:bg-slate-950 text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-3 text-left">Employee</th>
                  <th className="px-4 py-3 text-right">Leads</th>
                  <th className="px-4 py-3 text-right">Calls</th>
                  <th className="px-4 py-3 text-right">Connected</th>
                  <th className="px-4 py-3 text-right">Talk Time</th>
                  <th className="px-4 py-3 text-right">Conv %</th>
                  <th className="px-4 py-3 text-right">Follow-up %</th>
                  <th className="px-4 py-3 text-right">WA Sent / Read</th>
                  <th className="px-4 py-3 text-right">Break</th>
                  <th className="px-4 py-3 text-right">Avg Call Gap</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {rows.map((r) => (
                  <tr key={r.agent_id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-semibold">
                      {r.agent_name} <span className="text-slate-400">({r.role})</span>
                    </td>
                    <td className="px-4 py-3 text-right">{r.leads_handled}</td>
                    <td className="px-4 py-3 text-right font-semibold">{r.total_calls}</td>
                    <td className="px-4 py-3 text-right text-emerald-600 font-semibold">{r.connected_calls}</td>
                    <td className="px-4 py-3 text-right">{Math.round(r.talk_time_sec / 60)}m</td>
                    <td className="px-4 py-3 text-right font-semibold">{r.conversion_rate}%</td>
                    <td className="px-4 py-3 text-right">{r.followup_completion_rate}%</td>
                    <td className="px-4 py-3 text-right">{r.wa_sent} / {r.wa_read}</td>
                    <td className="px-4 py-3 text-right">{Math.round(r.break_time_sec / 60)}m</td>
                    <td className="px-4 py-3 text-right">{r.avg_gap_between_calls_sec}s</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : waData ? (
          <div className="space-y-6">
            <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
              {[
                ["Messages Sent", waData.summary.sent],
                ["Delivery Rate", `${waData.summary.delivery_rate}%`],
                ["Read Rate", `${waData.summary.read_rate}%`],
                ["Replies Received", waData.summary.replies],
                ["Failed", waData.summary.failed],
              ].map(([lbl, val]) => (
                <div key={String(lbl)} className="bg-white dark:bg-slate-900 rounded-2xl p-4 border border-slate-200 dark:border-slate-800">
                  <div className="text-xs text-slate-500">{lbl}</div>
                  <div className="text-2xl font-bold mt-1 text-[#2563EB]">{val}</div>
                </div>
              ))}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="bg-white dark:bg-slate-900 rounded-2xl p-6 border border-slate-200 dark:border-slate-800">
                <h3 className="text-sm font-semibold mb-3">Weekly WhatsApp Volume</h3>
                <WeeklyBarChart
                  data={(waData.weekly_chart || []).map((d: any) => ({
                    date: d.date,
                    primary: d.sent,
                    secondary: d.replies,
                  }))}
                  primaryLabel="Sent"
                  secondaryLabel="Replies"
                />
              </div>

              <div className="bg-white dark:bg-slate-900 rounded-2xl p-6 border border-slate-200 dark:border-slate-800 space-y-4">
                <h3 className="text-sm font-semibold">Template Category Distribution</h3>
                {(waData.template_category_distribution || []).map((c: any) => (
                  <div key={c.category} className="space-y-1 text-xs">
                    <div className="flex justify-between">
                      <span className="font-semibold">{c.category}</span>
                      <span>{c.count}</span>
                    </div>
                    <div className="w-full h-2 rounded-full bg-slate-100 overflow-hidden">
                      <div
                        className="h-full bg-[#2563EB]"
                        style={{
                          width: `${Math.min(100, c.count * 20)}%`,
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : null}
      </div>
    </AppShell>
  );
}
