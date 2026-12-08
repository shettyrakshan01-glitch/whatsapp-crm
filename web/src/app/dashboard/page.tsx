"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  Award,
  CalendarClock,
  CheckCircle2,
  Clock,
  MessageSquare,
  PhoneCall,
  PhoneMissed,
  TrendingUp,
  Users,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { useDialer } from "@/components/DialerContext";
import { WeeklyBarChart } from "@/components/WeeklyBarChart";
import { apiFetch } from "@/lib/api";

function LiveTimer({ since }: { since: string }) {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setTick((t) => t + 1), 1000);
    return () => clearInterval(id);
  }, []);
  void tick;
  const diff = Math.max(
    0,
    Math.floor((Date.now() - new Date(since).getTime()) / 1000)
  );
  const h = Math.floor(diff / 3600);
  const m = String(Math.floor((diff % 3600) / 60)).padStart(2, "0");
  const s = String(diff % 60).padStart(2, "0");
  return <span className="font-mono">{h > 0 ? `${h}:${m}:${s}` : `${m}:${s}`}</span>;
}

export default function DashboardPage() {
  const { user } = useAuth();
  const { startCall } = useDialer();
  const isAdminOrMgr = user?.role === "ADMIN" || user?.role === "MANAGER";

  const [range, setRange] = useState<"7d" | "14d" | "30d">("7d");
  const [adminData, setAdminData] = useState<any>(null);
  const [agentData, setAgentData] = useState<any>(null);

  const load = useCallback(async () => {
    if (!user) return;
    if (isAdminOrMgr) {
      const res = await apiFetch(`/analytics/admin-dashboard?range=${range}`);
      setAdminData(res);
    } else {
      const res = await apiFetch(`/analytics/agent-dashboard?range=${range}`);
      setAgentData(res);
    }
  }, [user, isAdminOrMgr, range]);

  useEffect(() => {
    load();
  }, [load]);

  // Real-time presence sync for Admin Command Center (WebSocket + 5s poll)
  useEffect(() => {
    if (!user || !isAdminOrMgr) return;
    const onPresence = (ev: Event) => {
      const detail = (ev as CustomEvent).detail;
      if (!detail?.user_id) return;
      setAdminData((prev: any) => {
        if (!prev?.live_agents) return prev;
        return {
          ...prev,
          live_agents: prev.live_agents.map((a: any) =>
            a.id === detail.user_id
              ? {
                  ...a,
                  presence: detail.presence,
                  presence_updated_at: detail.presence_updated_at || new Date().toISOString(),
                }
              : a
          ),
        };
      });
    };
    window.addEventListener("pulsedesk:presence", onPresence);
    const poll = setInterval(load, 5000);
    return () => {
      window.removeEventListener("pulsedesk:presence", onPresence);
      clearInterval(poll);
    };
  }, [user, isAdminOrMgr, load]);

  const setPresence = async (presence: string) => {
    await apiFetch("/employees/me/presence", {
      method: "POST",
      body: JSON.stringify({ presence }),
    });
    load();
  };

  const presenceBadge = (p: string) => {
    if (p === "ON_CALL") return "bg-blue-100 text-[#2563EB]";
    if (p === "AVAILABLE") return "bg-emerald-100 text-emerald-700";
    if (p === "ON_BREAK") return "bg-amber-100 text-amber-800";
    return "bg-slate-200 text-slate-600";
  };

  return (
    <AppShell onImportCompleted={load}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-xl font-bold tracking-tight">
              {isAdminOrMgr ? "Admin Command Center" : `Welcome, ${user?.full_name}`}
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              {isAdminOrMgr
                ? "Live agent status timers, calling KPIs, leaderboard & lead pipeline"
                : "Your daily calling performance, follow-ups, target progress & WhatsApp activity"}
            </p>
          </div>

          <div className="flex items-center gap-3">
            {!isAdminOrMgr && agentData && (
              <div className="flex rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-1 text-xs font-semibold">
                {["AVAILABLE", "ON_BREAK", "OFFLINE"].map((st) => (
                  <button
                    key={st}
                    onClick={() => setPresence(st)}
                    className={`px-3 py-1 rounded-lg transition ${
                      agentData.presence === st
                        ? "bg-[#2563EB] text-white"
                        : "text-slate-500"
                    }`}
                  >
                    {st.replace("_", " ")}
                  </button>
                ))}
              </div>
            )}

            <select
              value={range}
              onChange={(e) => setRange(e.target.value as any)}
              className="px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-semibold"
            >
              <option value="7d">Last 7 Days</option>
              <option value="14d">Last 14 Days</option>
              <option value="30d">Last 30 Days</option>
            </select>
          </div>
        </div>

        {/* ADMIN DASHBOARD */}
        {isAdminOrMgr && adminData && (
          <>
            <div className="grid grid-cols-2 xl:grid-cols-4 gap-3 sm:gap-4">
              {[
                { label: "Total Calls", value: adminData.cards.total_calls, sub: `Range: ${range}`, icon: PhoneCall, cls: "bg-blue-50 dark:bg-blue-500/15 text-[#2563EB] dark:text-blue-400", accent: "border-t-[#2563EB]" },
                { label: "Connected Rate", value: `${adminData.cards.connected_rate}%`, sub: "Answered / Total", icon: TrendingUp, cls: "bg-emerald-50 dark:bg-emerald-500/15 text-emerald-600 dark:text-emerald-400", accent: "border-t-emerald-500" },
                { label: "Total Leads", value: adminData.cards.total_leads, sub: `${adminData.cards.unassigned_leads ?? 0} unassigned • ${Math.max(0, (adminData.cards.total_leads || 0) - (adminData.cards.unassigned_leads || 0))} assigned`, icon: Users, cls: "bg-indigo-50 dark:bg-indigo-500/15 text-indigo-600 dark:text-indigo-400", accent: "border-t-indigo-500" },
                { label: "Converted Leads", value: adminData.cards.converted_leads, sub: "Paid / Closed", icon: CheckCircle2, cls: "bg-teal-50 dark:bg-teal-500/15 text-teal-600 dark:text-teal-400", accent: "border-t-teal-500" },
              ].map((c) => {
                const Icon = c.icon;
                return (
                  <div
                    key={c.label}
                    className={`bg-white dark:bg-[#131C31] rounded-2xl p-3.5 sm:p-5 border border-slate-200 dark:border-slate-800 border-t-4 ${c.accent} shadow-sm flex items-start justify-between gap-2`}
                  >
                    <div className="min-w-0">
                      <div className="text-[11px] sm:text-xs font-semibold text-slate-500 dark:text-slate-400 truncate">{c.label}</div>
                      <div className="text-2xl sm:text-3xl font-bold mt-1.5 text-slate-900 dark:text-white">{c.value}</div>
                      <div className="text-[11px] text-slate-400 mt-1 truncate">{c.sub}</div>
                    </div>
                    <div className={`w-9 h-9 sm:w-10 sm:h-10 rounded-xl flex items-center justify-center shrink-0 ${c.cls}`}>
                      <Icon className="w-4 h-4 sm:w-5 sm:h-5" />
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
              <div className="lg:col-span-7 bg-white dark:bg-slate-900 rounded-2xl p-6 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold">Calls Overview ({range})</h3>
                  <Link href="/reports" className="text-xs text-[#2563EB] font-semibold hover:underline">
                    Full Reports →
                  </Link>
                </div>
                <WeeklyBarChart
                  data={(adminData.weekly_chart || []).map((d: any) => ({
                    date: d.date,
                    primary: d.total,
                    secondary: d.connected,
                  }))}
                  primaryLabel="Total Calls"
                  secondaryLabel="Connected"
                />
              </div>

              <div className="lg:col-span-5 bg-white dark:bg-slate-900 rounded-2xl p-6 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-3">
                <h3 className="text-sm font-semibold">Lead Status Distribution</h3>
                <div className="space-y-3">
                  {(adminData.status_distribution || []).map((st: any) => (
                    <div key={st.id} className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span className="font-medium">{st.name}</span>
                        <span className="text-slate-500">{st.count} ({st.percentage}%)</span>
                      </div>
                      <div className="w-full h-2 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                        <div className="h-full bg-[#2563EB] rounded-full" style={{ width: `${st.percentage}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* Agent Lead Allocation */}
            <div className="bg-white dark:bg-slate-900 rounded-2xl p-6 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold flex items-center gap-2">
                    <Users className="w-4 h-4 text-[#2563EB]" /> Agent Lead Allocation
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Leads assigned to each team member, contacted progress &amp; conversions
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Link
                    href="/leads?assigned_to=UNASSIGNED"
                    className="px-2.5 py-1 rounded-full bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 text-xs font-semibold border border-amber-200 dark:border-amber-800"
                  >
                    Unassigned: {adminData.cards.unassigned_leads ?? 0}
                  </Link>
                  <Link
                    href="/employees#allocation-engine"
                    className="px-2.5 py-1 rounded-full bg-blue-50 dark:bg-blue-950/50 text-[#2563EB] text-xs font-semibold border border-blue-200 dark:border-blue-800 hover:underline"
                  >
                    Allocation Engine
                  </Link>
                  <Link href="/leads" className="text-xs text-[#2563EB] font-semibold hover:underline">
                    Allocate / Manage Leads →
                  </Link>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-slate-50 dark:bg-slate-950 text-slate-500 uppercase">
                    <tr>
                      <th className="px-3 py-2.5 text-left">Agent / Employee</th>
                      <th className="px-3 py-2.5 text-left">Role</th>
                      <th className="px-3 py-2.5 text-right">Leads Given</th>
                      <th className="px-3 py-2.5 text-right">Contacted</th>
                      <th className="px-3 py-2.5 text-right">Pending</th>
                      <th className="px-3 py-2.5 text-right">Converted</th>
                      <th className="px-3 py-2.5 text-left w-36">Share</th>
                      <th className="px-3 py-2.5 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {(adminData.agent_lead_allocation || []).map((ag: any) => {
                      const pct =
                        adminData.cards.total_leads > 0
                          ? Math.round((ag.assigned_leads / adminData.cards.total_leads) * 100)
                          : 0;
                      return (
                        <tr key={ag.id} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                          <td className="px-3 py-2.5 font-semibold">{ag.full_name}</td>
                          <td className="px-3 py-2.5">
                            <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950 text-[#2563EB] font-semibold">
                              {ag.role}
                            </span>
                          </td>
                          <td className="px-3 py-2.5 text-right">
                            <span className="px-2.5 py-0.5 rounded-full bg-blue-100 dark:bg-blue-950 text-[#2563EB] font-bold">
                              {ag.assigned_leads}
                            </span>
                          </td>
                          <td className="px-3 py-2.5 text-right font-semibold text-emerald-600">
                            {ag.contacted_leads}
                          </td>
                          <td className="px-3 py-2.5 text-right text-amber-600 font-semibold">
                            {ag.pending_leads}
                          </td>
                          <td className="px-3 py-2.5 text-right font-semibold text-slate-700 dark:text-slate-300">
                            {ag.converted_leads}
                          </td>
                          <td className="px-3 py-2.5">
                            <div className="flex items-center gap-2">
                              <div className="flex-1 h-2 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                                <div className="h-full bg-[#2563EB] rounded-full" style={{ width: `${pct}%` }} />
                              </div>
                              <span className="text-[11px] text-slate-400 w-8 text-right">{pct}%</span>
                            </div>
                          </td>
                          <td className="px-3 py-2.5 text-right">
                            <Link
                              href={`/leads?assigned_to=${ag.id}`}
                              className="text-[#2563EB] font-semibold hover:underline"
                            >
                              View Leads →
                            </Link>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              {/* Live Agents Panel */}
              <div className="bg-white dark:bg-slate-900 rounded-2xl p-6 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-4">
                <h3 className="text-sm font-semibold flex items-center gap-2">
                  <Activity className="w-4 h-4 text-[#2563EB]" /> Live Agents Panel
                </h3>
                <div className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
                  {(adminData.live_agents || []).map((a: any) => (
                    <div key={a.id} className="py-2.5 flex items-center justify-between">
                      <div>
                        <div className="font-semibold">{a.full_name}</div>
                        <div className="text-slate-400">
                          {a.role} • <b>{a.assigned_leads ?? 0} leads</b> • Mode: <b>{a.calling_mode}</b> • {a.calls_in_range} calls
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="text-[11px] text-slate-500">
                          <LiveTimer since={a.presence_updated_at} />
                        </span>
                        <span className={`px-2.5 py-0.5 rounded-full font-semibold ${presenceBadge(a.presence)}`}>
                          {a.presence}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Leaderboard */}
              <div className="bg-white dark:bg-slate-900 rounded-2xl p-6 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-4">
                <h3 className="text-sm font-semibold flex items-center gap-2">
                  <Award className="w-4 h-4 text-[#2563EB]" /> Team Leaderboard
                </h3>
                <div className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
                  {(adminData.leaderboard || []).map((row: any, idx: number) => (
                    <div key={row.id} className="py-2.5 flex items-center justify-between">
                      <div className="flex items-center gap-2.5">
                        <span className="w-6 h-6 rounded-full bg-blue-50 text-[#2563EB] font-bold flex items-center justify-center">
                          {idx + 1}
                        </span>
                        <div>
                          <div className="font-semibold">{row.full_name}</div>
                          <div className="text-slate-400">
                            {row.assigned_leads ?? 0} leads • {row.total_calls} calls • {row.connected_calls} connected • {Math.round(row.talk_time_sec / 60)}m talk
                          </div>
                        </div>
                      </div>
                      <div className="text-right">
                        <div className="font-bold text-emerald-600">{row.conversions} conv.</div>
                        <div className="text-[11px] text-slate-400">{row.conversion_rate}%</div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </>
        )}

        {/* AGENT DASHBOARD */}
        {!isAdminOrMgr && agentData && (
          <>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              {[
                { label: "Calls Today", value: agentData.cards.total_calls_today, icon: PhoneCall, cls: "bg-blue-50 text-[#2563EB]" },
                { label: "Connected", value: agentData.cards.connected_today, icon: CheckCircle2, cls: "bg-emerald-50 text-emerald-600" },
                { label: "Missed / Not Conn.", value: agentData.cards.missed_today, icon: PhoneMissed, cls: "bg-red-50 text-red-600" },
                { label: "Talk Time", value: `${Math.round(agentData.cards.talk_time_sec_today / 60)}m`, icon: Clock, cls: "bg-blue-50 text-[#2563EB]" },
                { label: "Follow-ups Today", value: agentData.cards.followups_due_today, icon: CalendarClock, cls: "bg-amber-50 text-amber-700" },
                { label: "Conversions Today", value: agentData.cards.conversions_today, icon: Award, cls: "bg-emerald-50 text-emerald-600" },
                { label: "WhatsApp Sent", value: agentData.cards.wa_sent_today, icon: MessageSquare, cls: "bg-blue-50 text-[#2563EB]" },
                { label: "WhatsApp Replies", value: agentData.cards.wa_replies_today, icon: MessageSquare, cls: "bg-emerald-50 text-emerald-600" },
              ].map((c) => {
                const Icon = c.icon;
                return (
                  <div key={c.label} className="bg-white dark:bg-slate-900 rounded-2xl p-4 border border-slate-200/80 dark:border-slate-800 shadow-sm flex items-center justify-between">
                    <div>
                      <div className="text-xs text-slate-500">{c.label}</div>
                      <div className="text-2xl font-bold mt-1">{c.value}</div>
                    </div>
                    <div className={`w-9 h-9 rounded-xl flex items-center justify-center ${c.cls}`}>
                      <Icon className="w-4 h-4" />
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Target vs Achieved Bar */}
            <div className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-2">
              <div className="flex justify-between text-xs font-semibold">
                <span>Daily Call Target Progress</span>
                <span className="text-[#2563EB]">
                  {agentData.target.achieved} / {agentData.target.daily_target} ({agentData.target.percentage}%)
                </span>
              </div>
              <div className="w-full h-3 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                <div className="h-full bg-[#2563EB] rounded-full transition-all" style={{ width: `${agentData.target.percentage}%` }} />
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-3">
                <h3 className="text-sm font-semibold">Calls Trend ({range})</h3>
                <WeeklyBarChart
                  data={(agentData.weekly_chart || []).map((d: any) => ({
                    date: d.date,
                    primary: d.total,
                    secondary: d.connected,
                  }))}
                />
              </div>

              <div className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-3">
                <h3 className="text-sm font-semibold">Today&apos;s Follow-ups (1-Click Call)</h3>
                <div className="divide-y divide-slate-100 dark:divide-slate-800 text-xs max-h-60 overflow-y-auto">
                  {(agentData.todays_followups || []).length === 0 ? (
                    <div className="py-6 text-center text-slate-400">All caught up!</div>
                  ) : (
                    agentData.todays_followups.map((f: any) => (
                      <div key={f.id} className="py-2.5 flex items-center justify-between gap-2">
                        <div>
                          <div className="font-semibold">{f.lead_name}</div>
                          <div className={f.is_overdue ? "text-red-600 font-semibold" : "text-slate-400"}>
                            {f.is_overdue ? "OVERDUE • " : ""}
                            {new Date(f.scheduled_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                          </div>
                        </div>
                        <button
                          onClick={() => startCall({ leadId: f.lead_id })}
                          className="px-3 py-1.5 rounded-xl bg-[#2563EB] text-white font-semibold inline-flex items-center gap-1"
                        >
                          <PhoneCall className="w-3 h-3" /> Call
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
}
