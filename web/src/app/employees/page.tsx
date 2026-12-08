"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, ArrowRightLeft, CheckCircle2, Plus, ShieldCheck, Shuffle, UserCheck, Users, UserX, X } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { apiFetch } from "@/lib/api";

export default function EmployeesPage() {
  const { user } = useAuth();
  const isAdminOrMgr = user?.role === "ADMIN" || user?.role === "MANAGER";
  const [employees, setEmployees] = useState<any[]>([]);
  const [allocSummary, setAllocSummary] = useState<any>({
    unassigned_count: 0,
    total_leads: 0,
    recent_allocations: [],
  });
  const [engineTab, setEngineTab] = useState<"SPLIT" | "TRANSFER">("SPLIT");
  const [splitAgentIds, setSplitAgentIds] = useState<string[]>([]);
  const [fromAgentId, setFromAgentId] = useState("");
  const [toAgentId, setToAgentId] = useState("");
  const [transferReason, setTransferReason] = useState("");
  const [engineBusy, setEngineBusy] = useState(false);

  const [addOpen, setAddOpen] = useState(false);
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    phone: "",
    password: "",
    role: "AGENT",
    can_bulk_upload: false,
  });
  const [offboardSource, setOffboardSource] = useState<any>(null);
  const [offboardTarget, setOffboardTarget] = useState("");
  const [offboardReason, setOffboardReason] = useState("Employee leaving organization");
  const [msg, setMsg] = useState<string | null>(null);

  const load = async () => {
    const [res, sum] = await Promise.all([
      apiFetch("/employees"),
      apiFetch("/leads/allocation-summary").catch(() => ({
        unassigned_count: 0,
        total_leads: 0,
        recent_allocations: [],
      })),
    ]);
    setEmployees(res);
    setAllocSummary(sum);
    setSplitAgentIds((prev) =>
      prev.length > 0
        ? prev
        : res.filter((e: any) => e.is_active).map((e: any) => e.id)
    );
  };

  useEffect(() => {
    if (user) load();
  }, [user]);

  const handleEqualSplit = async () => {
    if (!splitAgentIds.length) {
      setMsg("Select at least one active telecaller for equal split.");
      return;
    }
    setEngineBusy(true);
    try {
      const res = await apiFetch("/leads/allocate-unassigned", {
        method: "POST",
        body: JSON.stringify({
          agent_ids: splitAgentIds,
          reason: "Equal split round-robin via Lead Allocation Engine",
        }),
      });
      await load();
      setMsg(`Distributed ${res.allocated} unassigned lead(s) equally across ${splitAgentIds.length} telecaller(s).`);
    } catch (err: any) {
      setMsg(err.message);
    } finally {
      setEngineBusy(false);
    }
  };

  const handleAgentTransfer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!fromAgentId || !toAgentId || !transferReason.trim()) {
      setMsg("Select From Agent, To Agent, and enter a transfer reason.");
      return;
    }
    setEngineBusy(true);
    try {
      const res = await apiFetch("/leads/transfer-by-agent", {
        method: "POST",
        body: JSON.stringify({
          from_user_id: fromAgentId,
          to_user_id: toAgentId,
          reason: transferReason.trim(),
        }),
      });
      setTransferReason("");
      await load();
      setMsg(`Transferred ${res.transferred_count} lead(s) with audit trail.`);
    } catch (err: any) {
      setMsg(err.message);
    } finally {
      setEngineBusy(false);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch("/employees", { method: "POST", body: JSON.stringify(form) });
      setAddOpen(false);
      setForm({ full_name: "", email: "", phone: "", password: "", role: "AGENT", can_bulk_upload: false });
      await load();
      setMsg("Employee added");
    } catch (err: any) {
      setMsg(err.message);
    }
  };

  const toggleBulkPerm = async (emp: any) => {
    await apiFetch(`/employees/${emp.id}`, {
      method: "PATCH",
      body: JSON.stringify({ can_bulk_upload: !emp.can_bulk_upload }),
    });
    await load();
  };

  const handleOffboard = async () => {
    if (!offboardSource || !offboardTarget) return;
    const res = await apiFetch(`/employees/${offboardSource.id}/offboard-transfer`, {
      method: "POST",
      body: JSON.stringify({
        target_user_id: offboardTarget,
        reason: offboardReason,
        deactivate_employee: true,
      }),
    });
    setOffboardSource(null);
    await load();
    setMsg(`Transferred ${res.transferred_count} leads & deactivated employee.`);
  };

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-xl font-bold">Employees & Lead Allocation</h2>
            <p className="text-xs text-slate-500">
              Manage agents, bulk upload permissions, and one-click offboarding lead transfers
            </p>
          </div>
          <button
            onClick={() => setAddOpen(true)}
            className="px-4 py-2 rounded-xl bg-[#2563EB] text-white text-xs font-semibold flex items-center gap-1.5"
          >
            <Plus className="w-4 h-4" /> Add Employee
          </button>
        </div>

        {msg && (
          <div className="p-3 rounded-xl bg-blue-50 text-blue-700 text-xs font-semibold">{msg}</div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="bg-white dark:bg-slate-900 rounded-2xl p-4 border border-slate-200/80 dark:border-slate-800 shadow-sm">
            <div className="text-xs text-slate-500">Active Agents</div>
            <div className="text-2xl font-bold mt-1">
              {employees.filter((e) => e.is_active && e.role === "AGENT").length}
            </div>
          </div>
          <div className="bg-white dark:bg-slate-900 rounded-2xl p-4 border border-slate-200/80 dark:border-slate-800 shadow-sm">
            <div className="text-xs text-slate-500">Total Leads Assigned</div>
            <div className="text-2xl font-bold mt-1 text-[#2563EB]">
              {employees.reduce((sum, e) => sum + (e.assigned_leads_count || 0), 0)}
            </div>
          </div>
          <div className="bg-white dark:bg-slate-900 rounded-2xl p-4 border border-slate-200/80 dark:border-slate-800 shadow-sm">
            <div className="text-xs text-slate-500">Avg Leads / Active Agent</div>
            <div className="text-2xl font-bold mt-1">
              {(() => {
                const ag = employees.filter((e) => e.is_active && e.role === "AGENT");
                if (!ag.length) return 0;
                const total = ag.reduce((s, e) => s + (e.assigned_leads_count || 0), 0);
                return Math.round((total / ag.length) * 10) / 10;
              })()}
            </div>
          </div>
        </div>

        {/* LEAD ALLOCATION ENGINE — Asymmetric Hero + Segmented Workbench */}
        {isAdminOrMgr && (
          <section id="allocation-engine" className="space-y-4">
            {/* Tier 1: Dark Navy Command Capacity Strip */}
            <div className="bg-gradient-to-br from-[#0F172A] via-slate-900 to-slate-800 text-white rounded-2xl p-6 shadow-md border border-slate-800 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <Shuffle className="w-5 h-5 text-blue-400" />
                    <h3 className="text-base font-bold tracking-tight">Lead Allocation Engine</h3>
                  </div>
                  <p className="text-xs text-slate-300 mt-0.5">
                    Distribute unassigned leads across your telecalling team &amp; balance workload
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs font-semibold">
                  <span className="px-3 py-1 rounded-full bg-amber-500/20 text-amber-300 border border-amber-400/30">
                    {allocSummary.unassigned_count} Unassigned Leads
                  </span>
                  <span className="px-3 py-1 rounded-full bg-blue-500/20 text-blue-200 border border-blue-400/30 inline-flex items-center gap-1">
                    <ShieldCheck className="w-3.5 h-3.5" /> Strict Audit Trail
                  </span>
                </div>
              </div>

              {/* Team Capacity Bar Grid */}
              <div>
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
                  Team Capacity Snapshot
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  {employees
                    .filter((e) => e.is_active)
                    .map((emp) => {
                      const maxLeads = Math.max(
                        1,
                        ...employees.map((x) => x.assigned_leads_count || 0)
                      );
                      const pct = Math.round(((emp.assigned_leads_count || 0) / maxLeads) * 100);
                      return (
                        <div
                          key={emp.id}
                          className="rounded-xl bg-white/5 border border-white/10 p-3 space-y-2"
                        >
                          <div className="flex items-center justify-between gap-2 text-xs">
                            <span className="font-semibold truncate">
                              {emp.full_name}
                              {emp.role !== "AGENT" ? ` (${emp.role})` : ""}
                            </span>
                            <span className="text-blue-300 font-bold whitespace-nowrap">
                              {emp.assigned_leads_count} leads
                            </span>
                          </div>
                          <div className="w-full h-1.5 rounded-full bg-white/10 overflow-hidden">
                            <div
                              className="h-full rounded-full bg-blue-400 transition-all"
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                        </div>
                      );
                    })}
                </div>
              </div>
            </div>

            {/* Tier 2: Asymmetric Segmented Action Workbench (7 cols) + Audit Feed (5 cols) */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
              <div className="lg:col-span-7 bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="inline-flex p-1 rounded-xl bg-slate-100 dark:bg-slate-800 text-xs font-semibold">
                    <button
                      type="button"
                      onClick={() => setEngineTab("SPLIT")}
                      className={`px-4 py-2 rounded-lg transition flex items-center gap-1.5 ${
                        engineTab === "SPLIT"
                          ? "bg-[#2563EB] text-white shadow-sm"
                          : "text-slate-600 dark:text-slate-300"
                      }`}
                    >
                      <Shuffle className="w-3.5 h-3.5" /> Equal Split (Round-Robin)
                    </button>
                    <button
                      type="button"
                      onClick={() => setEngineTab("TRANSFER")}
                      className={`px-4 py-2 rounded-lg transition flex items-center gap-1.5 ${
                        engineTab === "TRANSFER"
                          ? "bg-[#0F172A] text-white shadow-sm"
                          : "text-slate-600 dark:text-slate-300"
                      }`}
                    >
                      <ArrowRightLeft className="w-3.5 h-3.5" /> Transfer All Leads
                    </button>
                  </div>
                </div>

                {engineTab === "SPLIT" ? (
                  <div className="space-y-4">
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-slate-500">
                        Distributes all <b>{allocSummary.unassigned_count}</b> unassigned leads equally among selected active telecallers.
                      </span>
                      <div className="flex gap-2 shrink-0">
                        <button
                          type="button"
                          onClick={() =>
                            setSplitAgentIds(employees.filter((e) => e.is_active).map((e) => e.id))
                          }
                          className="text-[#2563EB] font-semibold hover:underline"
                        >
                          Select All
                        </button>
                        <button
                          type="button"
                          onClick={() => setSplitAgentIds([])}
                          className="text-slate-400 hover:underline"
                        >
                          Clear
                        </button>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                      {employees
                        .filter((e) => e.is_active)
                        .map((emp) => {
                          const selected = splitAgentIds.includes(emp.id);
                          const share =
                            selected && splitAgentIds.length > 0 && allocSummary.unassigned_count > 0
                              ? Math.floor(allocSummary.unassigned_count / splitAgentIds.length) +
                                (splitAgentIds.indexOf(emp.id) <
                                allocSummary.unassigned_count % splitAgentIds.length
                                  ? 1
                                  : 0)
                              : 0;
                          return (
                            <button
                              key={emp.id}
                              type="button"
                              onClick={() =>
                                setSplitAgentIds((prev) =>
                                  prev.includes(emp.id)
                                    ? prev.filter((id) => id !== emp.id)
                                    : [...prev, emp.id]
                                )
                              }
                              className={`p-3 rounded-xl border text-left transition flex items-center justify-between gap-2 ${
                                selected
                                  ? "border-[#2563EB] bg-blue-50/70 dark:bg-blue-950/40"
                                  : "border-slate-200 dark:border-slate-800 hover:border-slate-300"
                              }`}
                            >
                              <div className="flex items-center gap-2.5 min-w-0">
                                <span
                                  className={`w-5 h-5 rounded-md flex items-center justify-center text-[11px] font-bold ${
                                    selected
                                      ? "bg-[#2563EB] text-white"
                                      : "bg-slate-200 dark:bg-slate-700 text-slate-500"
                                  }`}
                                >
                                  {selected ? "✓" : ""}
                                </span>
                                <div className="min-w-0">
                                  <div className="text-xs font-semibold truncate">
                                    {emp.full_name}
                                    {emp.role !== "AGENT" ? ` (${emp.role})` : ""}
                                  </div>
                                  <div className="text-[11px] text-slate-400">
                                    Current: {emp.assigned_leads_count} leads
                                  </div>
                                </div>
                              </div>
                              {share > 0 && (
                                <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-700 text-[11px] font-bold shrink-0">
                                  +{share}
                                </span>
                              )}
                            </button>
                          );
                        })}
                    </div>

                    <button
                      type="button"
                      disabled={engineBusy || splitAgentIds.length === 0}
                      onClick={handleEqualSplit}
                      className="w-full py-2.5 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold flex items-center justify-center gap-2 disabled:opacity-50"
                    >
                      <Users className="w-4 h-4" />
                      {engineBusy
                        ? "Distributing..."
                        : `Run Equal Split (${allocSummary.unassigned_count} Unassigned Leads)`}
                    </button>
                  </div>
                ) : (
                  <form onSubmit={handleAgentTransfer} className="space-y-4">
                    <p className="text-xs text-slate-500">
                      Transfer all assigned leads from one telecaller to another with an audit reason.
                    </p>
                    <div className="grid grid-cols-1 sm:grid-cols-11 gap-2 items-center">
                      <div className="sm:col-span-5">
                        <label className="text-[11px] font-semibold text-slate-500 block mb-1">
                          From Agent
                        </label>
                        <select
                          required
                          value={fromAgentId}
                          onChange={(e) => setFromAgentId(e.target.value)}
                          className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
                        >
                          <option value="">Select Telecaller</option>
                          {employees.map((e) => (
                            <option key={e.id} value={e.id}>
                              {e.full_name} ({e.assigned_leads_count} leads)
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="sm:col-span-1 flex justify-center pt-4">
                        <span className="w-7 h-7 rounded-full bg-slate-100 dark:bg-slate-800 flex items-center justify-center text-slate-500">
                          <ArrowRight className="w-3.5 h-3.5" />
                        </span>
                      </div>
                      <div className="sm:col-span-5">
                        <label className="text-[11px] font-semibold text-slate-500 block mb-1">
                          To Agent
                        </label>
                        <select
                          required
                          value={toAgentId}
                          onChange={(e) => setToAgentId(e.target.value)}
                          className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
                        >
                          <option value="">Select Telecaller</option>
                          {employees
                            .filter((e) => e.is_active && e.id !== fromAgentId)
                            .map((e) => (
                              <option key={e.id} value={e.id}>
                                {e.full_name} ({e.assigned_leads_count} leads)
                              </option>
                            ))}
                        </select>
                      </div>
                    </div>

                    <div>
                      <label className="text-[11px] font-semibold text-slate-500 block mb-1">
                        Transfer Reason *
                      </label>
                      <input
                        required
                        value={transferReason}
                        onChange={(e) => setTransferReason(e.target.value)}
                        placeholder="e.g. Shift change / Leave coverage"
                        className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
                      />
                    </div>

                    <button
                      disabled={engineBusy}
                      className="w-full py-2.5 rounded-xl bg-[#0F172A] hover:bg-slate-800 text-white text-xs font-semibold flex items-center justify-center gap-2 disabled:opacity-50"
                    >
                      <ArrowRightLeft className="w-4 h-4" />
                      {engineBusy ? "Transferring..." : "Transfer Leads"}
                    </button>
                  </form>
                )}
              </div>

              {/* Right 5 cols: Recent Strict Audit Log */}
              <div className="lg:col-span-5 bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200/80 dark:border-slate-800 shadow-sm flex flex-col justify-between space-y-3">
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                      Recent Allocation Audit Log
                    </h4>
                    <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                  </div>
                  <div className="divide-y divide-slate-100 dark:divide-slate-800 max-h-56 overflow-y-auto">
                    {(allocSummary.recent_allocations || []).length === 0 ? (
                      <div className="py-8 text-center text-xs text-slate-400">
                        No allocation or transfer events recorded yet.
                      </div>
                    ) : (
                      allocSummary.recent_allocations.map((ev: any) => (
                        <div key={ev.id} className="py-2.5 text-xs space-y-0.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold">
                              {ev.from_user_name} → {ev.to_user_name}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-[10px] font-semibold">
                              {ev.transfer_type}
                            </span>
                          </div>
                          <div className="text-[11px] text-slate-500 truncate">{ev.reason}</div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
                <div className="pt-2 border-t border-slate-100 dark:border-slate-800 text-[11px] text-slate-400 flex items-center gap-1.5">
                  <ShieldCheck className="w-3.5 h-3.5 text-[#2563EB]" />
                  All allocations are logged with strict audit trails.
                </div>
              </div>
            </div>
          </section>
        )}

        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 dark:bg-slate-950 text-xs text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-3 text-left">Employee</th>
                <th className="px-4 py-3 text-left">Role</th>
                <th className="px-4 py-3 text-left">Assigned Leads</th>
                <th className="px-4 py-3 text-left">Bulk Upload</th>
                <th className="px-4 py-3 text-left">Status</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {employees.map((e) => (
                <tr key={e.id}>
                  <td className="px-4 py-3">
                    <div className="font-semibold">{e.full_name}</div>
                    <div className="text-xs text-slate-400">{e.email}</div>
                  </td>
                  <td className="px-4 py-3">
                    <span className="px-2.5 py-0.5 rounded-full bg-blue-50 text-[#2563EB] text-xs font-semibold">
                      {e.role}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <span className="px-2.5 py-0.5 rounded-full bg-blue-100 dark:bg-blue-950 text-[#2563EB] text-xs font-bold">
                        {e.assigned_leads_count} leads
                      </span>
                      <Link
                        href={`/leads?assigned_to=${e.id}`}
                        className="text-[11px] font-semibold text-[#2563EB] hover:underline"
                      >
                        View
                      </Link>
                    </div>
                    <div className="text-[11px] text-slate-400 mt-1">
                      {e.contacted_leads_count ?? 0} contacted • {e.pending_leads_count ?? 0} pending •{" "}
                      {e.converted_leads_count ?? 0} conv.
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <button
                      onClick={() => toggleBulkPerm(e)}
                      className={`px-2.5 py-1 rounded-lg text-xs font-semibold ${
                        e.can_bulk_upload
                          ? "bg-emerald-100 text-emerald-700"
                          : "bg-slate-100 text-slate-500"
                      }`}
                    >
                      {e.can_bulk_upload ? "Enabled" : "Disabled"}
                    </button>
                  </td>
                  <td className="px-4 py-3">
                    {e.is_active ? (
                      <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-600">
                        <UserCheck className="w-3.5 h-3.5" /> Active
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-xs font-semibold text-red-600">
                        <UserX className="w-3.5 h-3.5" /> Inactive
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {e.is_active && e.id !== user?.id && (
                      <button
                        onClick={() => {
                          setOffboardSource(e);
                          setOffboardTarget("");
                        }}
                        className="px-3 py-1.5 rounded-xl border border-amber-300 bg-amber-50 text-amber-800 text-xs font-semibold inline-flex items-center gap-1"
                      >
                        <ArrowRightLeft className="w-3.5 h-3.5" /> Offboard & Transfer All
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {addOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <form
            onSubmit={handleCreate}
            className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-3 shadow-xl"
          >
            <div className="flex justify-between items-center">
              <h3 className="font-bold">Add Employee</h3>
              <button type="button" onClick={() => setAddOpen(false)}><X className="w-4 h-4" /></button>
            </div>
            <input required placeholder="Full Name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm" />
            <input required type="email" placeholder="Work Email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm" />
            <input placeholder="Phone" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm" />
            <input required type="password" minLength={8} placeholder="Initial Password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm" />
            <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm">
              <option value="AGENT">Agent (Telecaller)</option>
              <option value="MANAGER">Manager</option>
              <option value="ADMIN">Admin</option>
            </select>
            <label className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={form.can_bulk_upload} onChange={(e) => setForm({ ...form, can_bulk_upload: e.target.checked })} />
              Allow Bulk Excel Upload
            </label>
            <button className="w-full py-2.5 rounded-xl bg-[#2563EB] text-white text-sm font-semibold">
              Create Employee
            </button>
          </form>
        </div>
      )}

      {offboardSource && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-4 shadow-xl">
            <div className="flex justify-between items-center">
              <h3 className="font-bold">Offboard {offboardSource.full_name}</h3>
              <button onClick={() => setOffboardSource(null)}><X className="w-4 h-4" /></button>
            </div>
            <p className="text-xs text-slate-500">
              Transfer all {offboardSource.assigned_leads_count} assigned leads & pending follow-ups to another employee and deactivate this account.
            </p>
            <select
              value={offboardTarget}
              onChange={(e) => setOffboardTarget(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
            >
              <option value="">Select Receiving Employee</option>
              {employees
                .filter((x) => x.is_active && x.id !== offboardSource.id)
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.full_name} ({x.role})
                  </option>
                ))}
            </select>
            <input
              value={offboardReason}
              onChange={(e) => setOffboardReason(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm"
            />
            <button
              onClick={handleOffboard}
              className="w-full py-2.5 rounded-xl bg-red-600 text-white text-sm font-semibold"
            >
              Transfer All Leads & Deactivate
            </button>
          </div>
        </div>
      )}
    </AppShell>
  );
}
