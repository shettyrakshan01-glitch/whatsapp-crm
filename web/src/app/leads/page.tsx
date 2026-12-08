"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ArrowRightLeft,
  CalendarPlus,
  CheckSquare,
  ChevronDown,
  Download,
  Megaphone,
  MessageSquare,
  MoreHorizontal,
  PhoneCall,
  Plus,
  Search,
  Send,
  ShieldAlert,
  Tag,
  Users,
  Volume2,
  X,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { useDialer } from "@/components/DialerContext";
import { BulkWhatsAppModal } from "@/components/modals/BulkWhatsAppModal";
import { SendWhatsAppModal } from "@/components/modals/SendWhatsAppModal";
import { API_BASE, apiFetch, downloadWithAuth, getStoredToken } from "@/lib/api";

function TimelineAudio({ callId }: { callId: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const load = async () => {
    const token = getStoredToken();
    const res = await fetch(`${API_BASE}/calls/${callId}/recording`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) return;
    setSrc(URL.createObjectURL(await res.blob()));
  };
  if (src) return <audio controls autoPlay src={src} className="h-8 w-full mt-1.5" />;
  return (
    <button
      onClick={load}
      className="mt-1.5 px-2.5 py-1 rounded-lg bg-blue-50 text-[#2563EB] text-[11px] font-semibold inline-flex items-center gap-1"
    >
      <Volume2 className="w-3 h-3" /> Play Recording
    </button>
  );
}

const STATUS_BADGE: Record<string, string> = {
  green: "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300",
  orange: "bg-amber-50 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300",
  red: "bg-red-50 text-red-700 dark:bg-red-500/15 dark:text-red-300",
  blue: "bg-blue-50 text-[#2563EB] dark:bg-blue-500/15 dark:text-blue-300",
};

export default function LeadsWorkspacePage() {
  const { user, refreshCounts } = useAuth();
  const { startCall } = useDialer();
  const isAdminOrMgr = user?.role === "ADMIN" || user?.role === "MANAGER";

  const [leads, setLeads] = useState<any[]>([]);
  const [statuses, setStatuses] = useState<any[]>([]);
  const [statusCounts, setStatusCounts] = useState<Record<string, number>>({});
  const [employees, setEmployees] = useState<any[]>([]);

  const [search, setSearch] = useState("");
  const [statusTab, setStatusTab] = useState("all");
  const [agentFilter, setAgentFilter] = useState("");
  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null);
  const [mobileDetailOpen, setMobileDetailOpen] = useState(false);
  const [detail, setDetail] = useState<any>(null);
  const [workspaceTab, setWorkspaceTab] = useState<"timeline" | "disposition" | "details">("timeline");

  const [checkedIds, setCheckedIds] = useState<string[]>([]);
  const [actionsMenuOpen, setActionsMenuOpen] = useState(false);

  const [noteText, setNoteText] = useState("");
  const [dispCode, setDispCode] = useState("INTERESTED");
  const [dispNote, setDispNote] = useState("");
  const [dispFollowup, setDispFollowup] = useState("");
  const [saving, setSaving] = useState(false);

  const [addModalOpen, setAddModalOpen] = useState(false);
  const [newLead, setNewLead] = useState({ name: "", phone: "", email: "", source: "Manual", note: "" });
  const [allocModalOpen, setAllocModalOpen] = useState(false);
  const [allocMode, setAllocMode] = useState<"EQUAL_SPLIT" | "SINGLE" | "CUSTOM_COUNT">("EQUAL_SPLIT");
  const [allocAgents, setAllocAgents] = useState<string[]>([]);
  const [allocCustomCounts, setAllocCustomCounts] = useState<Record<string, number>>({});
  const [allocReason, setAllocReason] = useState("Team lead allocation");
  const [transferModalOpen, setTransferModalOpen] = useState(false);
  const [transferTo, setTransferTo] = useState("");
  const [transferReason, setTransferReason] = useState("");
  const [waModalOpen, setWaModalOpen] = useState(false);
  const [bulkWaModalOpen, setBulkWaModalOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 3500);
  };

  const loadLeads = useCallback(async () => {
    const params = new URLSearchParams();
    if (search) params.set("search", search);
    if (statusTab && statusTab !== "all") params.set("status_slug", statusTab);
    if (agentFilter) params.set("assigned_to", agentFilter);
    const res = await apiFetch(`/leads?${params.toString()}`);
    setLeads(res.items || []);
    setStatuses(res.statuses || []);
    setStatusCounts(res.status_counts || {});
    if (!selectedLeadId && res.items?.length > 0) {
      setSelectedLeadId(res.items[0].id);
    }
  }, [search, statusTab, agentFilter, selectedLeadId]);

  const loadDetail = useCallback(async (id: string) => {
    const res = await apiFetch(`/leads/${id}`);
    setDetail(res);
    if (res.dispositions?.length > 0) {
      setDispCode(res.dispositions[0].code);
    }
  }, []);

  const loadEmployees = useCallback(() => {
    apiFetch("/employees").then(setEmployees).catch(() => {});
  }, []);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const assignedParam = new URLSearchParams(window.location.search).get("assigned_to");
      if (assignedParam) setAgentFilter(assignedParam);
    }
  }, []);

  useEffect(() => {
    if (!user) return;
    loadLeads();
    loadEmployees();
  }, [user, loadLeads, loadEmployees]);

  useEffect(() => {
    if (selectedLeadId) {
      loadDetail(selectedLeadId).catch(() => setDetail(null));
    }
  }, [selectedLeadId, loadDetail]);

  const handleAddNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedLeadId || !noteText.trim()) return;
    setSaving(true);
    try {
      await apiFetch(`/leads/${selectedLeadId}/notes`, {
        method: "POST",
        body: JSON.stringify({ note: noteText }),
      });
      setNoteText("");
      await loadDetail(selectedLeadId);
      showToast("Note added");
    } finally {
      setSaving(false);
    }
  };

  const handleSubmitDisposition = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedLeadId) return;
    setSaving(true);
    try {
      await apiFetch(`/leads/${selectedLeadId}/disposition`, {
        method: "POST",
        body: JSON.stringify({
          disposition_code: dispCode,
          note: dispNote || undefined,
          next_followup_at: dispFollowup ? new Date(dispFollowup).toISOString() : undefined,
        }),
      });
      setDispNote("");
      setDispFollowup("");
      await Promise.all([loadDetail(selectedLeadId), loadLeads(), refreshCounts()]);
      setWorkspaceTab("timeline");
      showToast("Disposition & follow-up saved");
    } catch (err: any) {
      showToast(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleStatusChange = async (newStatusId: string) => {
    if (!selectedLeadId) return;
    await apiFetch(`/leads/${selectedLeadId}`, {
      method: "PATCH",
      body: JSON.stringify({ status_id: newStatusId }),
    });
    await Promise.all([loadDetail(selectedLeadId), loadLeads()]);
    showToast("Status updated");
  };

  const handleSingleReassign = async (toUserId: string) => {
    if (!selectedLeadId || !toUserId) return;
    await apiFetch("/leads/transfer", {
      method: "POST",
      body: JSON.stringify({
        lead_ids: [selectedLeadId],
        to_user_id: toUserId,
        reason: "Reassigned from lead workspace",
      }),
    });
    await Promise.all([loadDetail(selectedLeadId), loadLeads(), loadEmployees()]);
    showToast("Agent updated");
  };

  const handleAddLead = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await apiFetch("/leads", {
        method: "POST",
        body: JSON.stringify(newLead),
      });
      setAddModalOpen(false);
      setNewLead({ name: "", phone: "", email: "", source: "Manual", note: "" });
      setSelectedLeadId(created.id);
      await Promise.all([loadLeads(), loadEmployees(), refreshCounts()]);
      showToast("Lead created");
    } catch (err: any) {
      showToast(err.message);
    }
  };

  const handleBulkAllocate = async () => {
    const ids = checkedIds.length > 0 ? checkedIds : selectedLeadId ? [selectedLeadId] : [];
    if (!ids.length) return;
    try {
      await apiFetch("/leads/allocate", {
        method: "POST",
        body: JSON.stringify({
          lead_ids: ids,
          mode: allocMode,
          agent_ids: allocAgents,
          custom_counts: allocCustomCounts,
          reason: allocReason,
        }),
      });
      setAllocModalOpen(false);
      setCheckedIds([]);
      await Promise.all([loadLeads(), loadEmployees()]);
      if (selectedLeadId) await loadDetail(selectedLeadId);
      showToast(`Allocated ${ids.length} lead(s)`);
    } catch (err: any) {
      showToast(err.message);
    }
  };

  const handleTransfer = async () => {
    const ids = checkedIds.length > 0 ? checkedIds : selectedLeadId ? [selectedLeadId] : [];
    if (!ids.length || !transferTo || !transferReason.trim()) return;
    try {
      await apiFetch("/leads/transfer", {
        method: "POST",
        body: JSON.stringify({
          lead_ids: ids,
          to_user_id: transferTo,
          reason: transferReason,
        }),
      });
      setTransferModalOpen(false);
      setTransferReason("");
      setCheckedIds([]);
      await Promise.all([loadLeads(), loadEmployees()]);
      if (selectedLeadId) await loadDetail(selectedLeadId);
      showToast(`Transferred ${ids.length} lead(s)`);
    } catch (err: any) {
      showToast(err.message);
    }
  };

  const handleDpdpErase = async () => {
    if (!selectedLeadId) return;
    if (!confirm("Anonymize and erase this lead under DPDP Act?")) return;
    await apiFetch(`/leads/${selectedLeadId}/dpdp-erase`, {
      method: "POST",
      body: JSON.stringify({ reason: "Admin DPDP erasure request" }),
    });
    setSelectedLeadId(null);
    setDetail(null);
    await Promise.all([loadLeads(), loadEmployees(), refreshCounts()]);
    showToast("Lead anonymized under DPDP Act");
  };

  const activeLead = detail?.lead;

  return (
    <AppShell onImportCompleted={loadLeads}>
      {toast && (
        <div className="fixed bottom-5 left-1/2 -translate-x-1/2 z-50 px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold shadow-lg">
          {toast}
        </div>
      )}

      <div className="flex flex-col h-[calc(100vh-10.5rem)] lg:h-[calc(100vh-7.5rem)] gap-3 sm:gap-4">
        {/* Minimal Top Header */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <h2 className="text-lg font-bold tracking-tight">Leads</h2>
            <span className="px-2.5 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 text-xs font-semibold">
              {statusCounts.all ?? leads.length}
            </span>

            {checkedIds.length > 0 && isAdminOrMgr && (
              <div className="flex items-center gap-1.5 pl-3 border-l border-slate-200 dark:border-slate-700">
                <span className="text-xs font-semibold text-[#2563EB] mr-1">
                  {checkedIds.length} selected
                </span>
                <button
                  onClick={() => setAllocModalOpen(true)}
                  className="px-2.5 py-1 rounded-lg bg-[#2563EB] text-white text-xs font-semibold"
                >
                  Allocate
                </button>
                <button
                  onClick={() => setTransferModalOpen(true)}
                  className="px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-semibold"
                >
                  Transfer
                </button>
                <button
                  onClick={() => setBulkWaModalOpen(true)}
                  className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white text-xs font-semibold"
                >
                  Bulk Message
                </button>
                <button
                  onClick={() => setCheckedIds([])}
                  className="px-2 py-1 text-xs text-slate-400 hover:text-slate-600"
                >
                  Clear
                </button>
              </div>
            )}
          </div>

          <div className="flex items-center gap-2">
            {isAdminOrMgr && (
              <select
                value={agentFilter}
                onChange={(e) => setAgentFilter(e.target.value)}
                className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium"
              >
                <option value="">All Agents</option>
                <option value="UNASSIGNED">Unassigned</option>
                {employees.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.full_name} ({e.assigned_leads_count ?? 0})
                  </option>
                ))}
              </select>
            )}

            <button
              onClick={() => setAddModalOpen(true)}
              className="px-3.5 py-2 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold flex items-center gap-1.5"
            >
              <Plus className="w-3.5 h-3.5" /> Add Lead
            </button>

            <div className="relative">
              <button
                type="button"
                onClick={() => setActionsMenuOpen((o) => !o)}
                className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-semibold inline-flex items-center gap-1.5 hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                <MoreHorizontal className="w-4 h-4" />
                <ChevronDown className="w-3 h-3 text-slate-400" />
              </button>

              {actionsMenuOpen && (
                <>
                  <div
                    className="fixed inset-0 z-30"
                    onClick={() => setActionsMenuOpen(false)}
                  />
                  <div className="absolute right-0 mt-1.5 w-48 z-40 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-lg py-1.5 text-xs">
                    <button
                      onClick={() => {
                        setActionsMenuOpen(false);
                        setBulkWaModalOpen(true);
                      }}
                      className="w-full px-3.5 py-2 text-left hover:bg-slate-50 dark:hover:bg-slate-800 flex items-center gap-2 font-medium text-emerald-700 dark:text-emerald-400"
                    >
                      <Megaphone className="w-3.5 h-3.5" /> Bulk Message
                    </button>
                    {isAdminOrMgr && (
                      <>
                        <Link
                          href="/employees#allocation-engine"
                          onClick={() => setActionsMenuOpen(false)}
                          className="w-full px-3.5 py-2 text-left hover:bg-slate-50 dark:hover:bg-slate-800 flex items-center gap-2 font-medium"
                        >
                          <Users className="w-3.5 h-3.5 text-[#2563EB]" /> Allocation Engine
                        </Link>
                        <div className="my-1 border-t border-slate-100 dark:border-slate-800" />
                        <button
                          onClick={() => {
                            setActionsMenuOpen(false);
                            downloadWithAuth("/leads/export?format=xlsx", "leads.xlsx");
                          }}
                          className="w-full px-3.5 py-2 text-left hover:bg-slate-50 dark:hover:bg-slate-800 flex items-center gap-2"
                        >
                          <Download className="w-3.5 h-3.5 text-slate-400" /> Export Excel
                        </button>
                        <button
                          onClick={() => {
                            setActionsMenuOpen(false);
                            downloadWithAuth("/leads/export?format=csv", "leads.csv");
                          }}
                          className="w-full px-3.5 py-2 text-left hover:bg-slate-50 dark:hover:bg-slate-800 flex items-center gap-2"
                        >
                          <Download className="w-3.5 h-3.5 text-slate-400" /> Export CSV
                        </button>
                        <button
                          onClick={() => {
                            setActionsMenuOpen(false);
                            downloadWithAuth("/leads/export?format=pdf", "leads.pdf");
                          }}
                          className="w-full px-3.5 py-2 text-left hover:bg-slate-50 dark:hover:bg-slate-800 flex items-center gap-2"
                        >
                          <Download className="w-3.5 h-3.5 text-slate-400" /> Export PDF
                        </button>
                      </>
                    )}
                  </div>
                </>
              )}
            </div>
          </div>
        </div>

        {/* Clean 2-Pane Split (Mobile master/detail view) */}
        <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* LEFT: Clean Lead Directory */}
          <div
            className={`${
              mobileDetailOpen ? "hidden lg:flex" : "flex"
            } lg:col-span-4 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm flex-col min-h-0`}
          >
            <div className="p-3.5 border-b border-slate-100 dark:border-slate-800 space-y-2.5">
              <div className="flex items-center gap-2">
                <div className="relative flex-1">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
                  <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search leads..."
                    className="w-full pl-8 pr-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs outline-none focus:ring-2 focus:ring-blue-500/30"
                  />
                </div>
                <select
                  value={statusTab}
                  onChange={(e) => setStatusTab(e.target.value)}
                  className="px-2.5 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs font-medium max-w-[130px]"
                >
                  <option value="all">All ({statusCounts.all || 0})</option>
                  {statuses.map((st) => (
                    <option key={st.id} value={st.slug}>
                      {st.name} ({statusCounts[st.slug] || 0})
                    </option>
                  ))}
                </select>
              </div>

              {isAdminOrMgr && leads.length > 0 && (
                <label className="inline-flex items-center gap-2 text-[11px] text-slate-400 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={leads.length > 0 && checkedIds.length === leads.length}
                    onChange={() =>
                      setCheckedIds(
                        checkedIds.length === leads.length ? [] : leads.map((l) => l.id)
                      )
                    }
                  />
                  Select all ({leads.length})
                </label>
              )}
            </div>

            <div className="flex-1 overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800">
              {leads.length === 0 ? (
                <div className="p-8 text-center text-xs text-slate-400">
                  No leads match the current filters.
                </div>
              ) : (
                leads.map((lead) => {
                  const selected = lead.id === selectedLeadId;
                  const checked = checkedIds.includes(lead.id);
                  return (
                    <div
                      key={lead.id}
                      onClick={() => {
                        setSelectedLeadId(lead.id);
                        setMobileDetailOpen(true);
                      }}
                      className={`px-4 py-3.5 cursor-pointer transition flex items-start gap-3 ${
                        selected
                          ? "bg-blue-50/70 dark:bg-blue-950/30 border-l-2 border-l-[#2563EB]"
                          : "hover:bg-slate-50/70 dark:hover:bg-slate-800/40"
                      }`}
                    >
                      {isAdminOrMgr && (
                        <input
                          type="checkbox"
                          checked={checked}
                          onClick={(e) => e.stopPropagation()}
                          onChange={() =>
                            setCheckedIds((prev) =>
                              prev.includes(lead.id)
                                ? prev.filter((x) => x !== lead.id)
                                : [...prev, lead.id]
                            )
                          }
                          className="mt-1"
                        />
                      )}
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-sm truncate">{lead.name}</span>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${
                              STATUS_BADGE[lead.status_color] || STATUS_BADGE.blue
                            }`}
                          >
                            {lead.status_name}
                          </span>
                        </div>
                        <div className="flex items-center justify-between gap-2 text-xs text-slate-400 mt-1">
                          <span className="truncate">{lead.phone}</span>
                          <span className="truncate text-[11px]">{lead.assigned_agent_name}</span>
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          {/* RIGHT: Clean Focused Workspace */}
          <div
            className={`${
              mobileDetailOpen ? "flex" : "hidden lg:flex"
            } lg:col-span-8 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm flex-col min-h-0`}
          >
            {!activeLead ? (
              <div className="flex-1 flex items-center justify-center text-xs text-slate-400">
                Select a lead from the list to view details &amp; activity
              </div>
            ) : (
              <>
                {/* Clean Profile Header */}
                <div className="px-4 sm:px-6 py-4 border-b border-slate-100 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <button
                      onClick={() => setMobileDetailOpen(false)}
                      className="lg:hidden p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300"
                      aria-label="Back to leads"
                    >
                      <ArrowLeft className="w-4 h-4" />
                    </button>
                    <div>
                      <div className="flex items-center gap-2.5">
                        <h3 className="text-base font-bold">{activeLead.name}</h3>
                        <span className="text-xs text-slate-400">• {activeLead.source || "Manual"}</span>
                      </div>
                      <div className="text-xs text-slate-500 mt-0.5">{activeLead.phone}</div>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      value={activeLead.status_id || ""}
                      onChange={(e) => handleStatusChange(e.target.value)}
                      aria-label="Lead Status"
                      className="px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs font-semibold"
                    >
                      {statuses.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name}
                        </option>
                      ))}
                    </select>

                    {isAdminOrMgr && (
                      <select
                        value={activeLead.assigned_to || ""}
                        onChange={(e) => handleSingleReassign(e.target.value)}
                        aria-label="Assigned Agent"
                        className="px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs font-medium"
                      >
                        <option value="" disabled>
                          Unassigned
                        </option>
                        {employees
                          .filter((e) => e.is_active)
                          .map((e) => (
                            <option key={e.id} value={e.id}>
                              {e.full_name}
                            </option>
                          ))}
                      </select>
                    )}

                    <button
                      onClick={() => startCall({ leadId: activeLead.id })}
                      className="px-3.5 py-1.5 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5"
                    >
                      <PhoneCall className="w-3.5 h-3.5" /> Call
                    </button>
                    <button
                      onClick={() => setWaModalOpen(true)}
                      className="px-3.5 py-1.5 rounded-xl bg-emerald-50 dark:bg-emerald-500/15 hover:bg-emerald-100 dark:hover:bg-emerald-500/25 text-emerald-700 dark:text-emerald-300 text-xs font-semibold inline-flex items-center gap-1.5"
                    >
                      <MessageSquare className="w-3.5 h-3.5" /> WhatsApp
                    </button>
                  </div>
                </div>

                {/* Clean Sub-Tabs */}
                <div className="px-6 border-b border-slate-100 dark:border-slate-800 flex items-center gap-6 text-xs font-semibold">
                  {[
                    ["timeline", "Activity & Notes"],
                    ["disposition", "Log Call / Follow-up"],
                    ["details", "Details & History"],
                  ].map(([k, lbl]) => (
                    <button
                      key={k}
                      onClick={() => setWorkspaceTab(k as any)}
                      className={`py-3 border-b-2 transition ${
                        workspaceTab === k
                          ? "border-[#2563EB] text-[#2563EB]"
                          : "border-transparent text-slate-500 hover:text-slate-700"
                      }`}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>

                {/* Tab Content */}
                {workspaceTab === "timeline" && (
                  <>
                    <div className="flex-1 overflow-y-auto px-6 py-4 space-y-3 bg-slate-50/40 dark:bg-slate-950/20">
                      {(detail?.timeline || []).length === 0 ? (
                        <div className="py-12 text-center text-xs text-slate-400">
                          No activity recorded yet.
                        </div>
                      ) : (
                        (detail?.timeline || []).map((ev: any) => (
                          <div
                            key={ev.id}
                            className="p-3.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-100 dark:border-slate-800 text-xs space-y-1.5"
                          >
                            <div className="flex items-center justify-between">
                              <span className="text-[10px] font-bold uppercase tracking-wide text-[#2563EB]">
                                {ev.event_type}
                              </span>
                              <span className="text-[11px] text-slate-400">
                                {new Date(ev.created_at).toLocaleString()}
                              </span>
                            </div>
                            <p className="text-slate-700 dark:text-slate-200 leading-relaxed">
                              {ev.summary}
                            </p>
                            {ev.payload?.has_recording && ev.payload?.call_id && (
                              <TimelineAudio callId={ev.payload.call_id} />
                            )}
                            <div className="text-[11px] text-slate-400">By {ev.actor_name}</div>
                          </div>
                        ))
                      )}
                    </div>

                    <form
                      onSubmit={handleAddNote}
                      className="px-6 py-3.5 border-t border-slate-100 dark:border-slate-800 flex items-center gap-2 bg-white dark:bg-slate-900"
                    >
                      <input
                        value={noteText}
                        onChange={(e) => setNoteText(e.target.value)}
                        placeholder="Add a quick note..."
                        className="flex-1 px-3.5 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs outline-none focus:ring-2 focus:ring-blue-500/20"
                      />
                      <button
                        disabled={saving}
                        className="px-4 py-2 rounded-xl bg-slate-900 dark:bg-slate-700 text-white text-xs font-semibold inline-flex items-center gap-1.5"
                      >
                        <Send className="w-3.5 h-3.5" /> Add Note
                      </button>
                    </form>
                  </>
                )}

                {workspaceTab === "disposition" && (
                  <div className="flex-1 overflow-y-auto p-6">
                    <form
                      onSubmit={handleSubmitDisposition}
                      className="max-w-lg space-y-4 bg-slate-50/70 dark:bg-slate-950/40 p-5 rounded-2xl border border-slate-200/80 dark:border-slate-800"
                    >
                      <div>
                        <h4 className="text-sm font-bold">Log Disposition &amp; Follow-up</h4>
                        <p className="text-xs text-slate-500 mt-0.5">
                          Record call outcome and optionally schedule the next callback.
                        </p>
                      </div>

                      <div>
                        <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300 mb-1">
                          Disposition
                        </label>
                        <select
                          value={dispCode}
                          onChange={(e) => setDispCode(e.target.value)}
                          className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs"
                        >
                          {(detail?.dispositions || []).map((d: any) => (
                            <option key={d.id} value={d.code}>
                              {d.label}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300 mb-1">
                          Next Follow-up (optional)
                        </label>
                        <input
                          type="datetime-local"
                          value={dispFollowup}
                          onChange={(e) => setDispFollowup(e.target.value)}
                          className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs"
                        />
                      </div>

                      <div>
                        <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300 mb-1">
                          Call Summary / Notes
                        </label>
                        <textarea
                          rows={3}
                          value={dispNote}
                          onChange={(e) => setDispNote(e.target.value)}
                          placeholder="What happened on the call..."
                          className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs"
                        />
                      </div>

                      <button
                        disabled={saving}
                        className="px-5 py-2.5 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5"
                      >
                        <CalendarPlus className="w-3.5 h-3.5" /> Save Disposition
                      </button>
                    </form>
                  </div>
                )}

                {workspaceTab === "details" && (
                  <div className="flex-1 overflow-y-auto p-6 pb-16 space-y-5 text-xs">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-800/40 space-y-2">
                        <div className="font-semibold text-slate-500">Contact Info</div>
                        <div>Email: <b>{activeLead.email || "—"}</b></div>
                        <div>Agent: <b>{activeLead.assigned_agent_name}</b></div>
                        <div className="flex flex-wrap gap-1 pt-1">
                          <Tag className="w-3.5 h-3.5 text-slate-400 mr-1" />
                          {(activeLead.tags || []).length === 0 ? (
                            <span className="text-slate-400">No tags</span>
                          ) : (
                            activeLead.tags.map((t: string) => (
                              <span key={t} className="px-2 py-0.5 rounded-full bg-blue-50 text-[#2563EB] text-[11px]">
                                {t}
                              </span>
                            ))
                          )}
                        </div>
                      </div>

                      <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-800/40 space-y-2">
                        <div className="font-semibold text-slate-500">Custom Fields</div>
                        {Object.entries(activeLead.custom_fields || {}).length === 0 ? (
                          <span className="text-slate-400">No custom fields</span>
                        ) : (
                          Object.entries(activeLead.custom_fields || {}).map(([k, v]) => (
                            <div key={k} className="flex justify-between">
                              <span className="text-slate-500 capitalize">{k}</span>
                              <span className="font-medium">{String(v)}</span>
                            </div>
                          ))
                        )}
                      </div>
                    </div>

                    {isAdminOrMgr && (
                      <div className="flex flex-wrap gap-2">
                        <button
                          onClick={() => setTransferModalOpen(true)}
                          className="px-4 py-2 rounded-xl border border-slate-200 dark:border-slate-700 font-semibold inline-flex items-center gap-1.5 hover:bg-slate-50"
                        >
                          <ArrowRightLeft className="w-3.5 h-3.5 text-[#2563EB]" /> Transfer Lead
                        </button>
                        <button
                          onClick={handleDpdpErase}
                          className="px-4 py-2 rounded-xl border border-red-200 text-red-600 font-semibold inline-flex items-center gap-1.5 hover:bg-red-50"
                        >
                          <ShieldAlert className="w-3.5 h-3.5" /> DPDP Erase Lead
                        </button>
                      </div>
                    )}

                    <div className="space-y-2">
                      <div className="font-semibold text-slate-500">Assignment History</div>
                      {(detail?.assignment_history || []).length === 0 ? (
                        <div className="text-slate-400">No transfer history.</div>
                      ) : (
                        <div className="space-y-1.5">
                          {(detail?.assignment_history || []).map((a: any) => (
                            <div key={a.id} className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/40 flex items-center justify-between gap-2">
                              <div>
                                <div className="font-medium">{a.from_agent} → {a.to_agent}</div>
                                <div className="text-slate-400 text-[11px]">{a.reason}</div>
                              </div>
                              <span className="px-2 py-0.5 rounded bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-[10px]">
                                {a.transfer_type}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      </div>

      {/* Add Lead Modal */}
      {addModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <form
            onSubmit={handleAddLead}
            className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-3 shadow-xl border border-slate-200 dark:border-slate-800"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-base flex items-center gap-2">
                <Plus className="w-4 h-4 text-blue-600" /> Add Lead
              </h3>
              <button type="button" onClick={() => setAddModalOpen(false)}>
                <X className="w-4 h-4" />
              </button>
            </div>
            <input
              required
              placeholder="Full Name *"
              value={newLead.name}
              onChange={(e) => setNewLead({ ...newLead, name: e.target.value })}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
            />
            <input
              required
              placeholder="Phone Number * (e.g. 9876543210)"
              value={newLead.phone}
              onChange={(e) => setNewLead({ ...newLead, phone: e.target.value })}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
            />
            <input
              placeholder="Email"
              value={newLead.email}
              onChange={(e) => setNewLead({ ...newLead, email: e.target.value })}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
            />
            <input
              placeholder="Source (Website, Referral...)"
              value={newLead.source}
              onChange={(e) => setNewLead({ ...newLead, source: e.target.value })}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
            />
            <textarea
              placeholder="Initial note"
              value={newLead.note}
              onChange={(e) => setNewLead({ ...newLead, note: e.target.value })}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
            />
            <button className="w-full py-2.5 rounded-xl bg-[#2563EB] text-white text-sm font-semibold">
              Save Lead
            </button>
          </form>
        </div>
      )}

      {/* Bulk Allocate Modal */}
      {allocModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-4 shadow-xl border border-slate-200 dark:border-slate-800">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-base flex items-center gap-2">
                <Users className="w-4 h-4 text-blue-600" /> Allocate Selected Leads
              </h3>
              <button onClick={() => setAllocModalOpen(false)}>
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="grid grid-cols-3 gap-2 text-xs font-semibold">
              {[
                ["EQUAL_SPLIT", "Equal Split"],
                ["SINGLE", "Single"],
                ["CUSTOM_COUNT", "Custom Count"],
              ].map(([m, lbl]) => (
                <button
                  key={m}
                  onClick={() => setAllocMode(m as any)}
                  className={`py-2 rounded-xl border ${
                    allocMode === m ? "bg-[#2563EB] text-white border-[#2563EB]" : "border-slate-300"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
            <div className="space-y-2 max-h-48 overflow-y-auto">
              {employees
                .filter((e) => e.is_active)
                .map((emp) => (
                  <div key={emp.id} className="flex items-center justify-between text-xs p-2 rounded-lg bg-slate-50 dark:bg-slate-800">
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type={allocMode === "SINGLE" ? "radio" : "checkbox"}
                        name="alloc-emp"
                        checked={allocAgents.includes(emp.id)}
                        onChange={() =>
                          allocMode === "SINGLE"
                            ? setAllocAgents([emp.id])
                            : setAllocAgents((prev) =>
                                prev.includes(emp.id)
                                  ? prev.filter((x) => x !== emp.id)
                                  : [...prev, emp.id]
                              )
                        }
                      />
                      <span className="font-medium">
                        {emp.full_name}{" "}
                        <span className="text-slate-400 font-normal">
                          ({emp.assigned_leads_count ?? 0} leads)
                        </span>
                      </span>
                    </label>
                    {allocMode === "CUSTOM_COUNT" && (
                      <input
                        type="number"
                        min={0}
                        placeholder="0"
                        value={allocCustomCounts[emp.id] || ""}
                        onChange={(e) =>
                          setAllocCustomCounts((p) => ({ ...p, [emp.id]: Number(e.target.value) }))
                        }
                        className="w-16 px-2 py-1 rounded border border-slate-300"
                      />
                    )}
                  </div>
                ))}
            </div>
            <input
              value={allocReason}
              onChange={(e) => setAllocReason(e.target.value)}
              placeholder="Reason"
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 text-xs"
            />
            <button
              onClick={handleBulkAllocate}
              className="w-full py-2.5 rounded-xl bg-[#2563EB] text-white text-sm font-semibold"
            >
              Allocate Now
            </button>
          </div>
        </div>
      )}

      {/* Transfer Modal */}
      {transferModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-4 shadow-xl border border-slate-200 dark:border-slate-800">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-base flex items-center gap-2">
                <CheckSquare className="w-4 h-4 text-blue-600" /> Transfer Lead(s)
              </h3>
              <button onClick={() => setTransferModalOpen(false)}>
                <X className="w-4 h-4" />
              </button>
            </div>
            <select
              value={transferTo}
              onChange={(e) => setTransferTo(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
            >
              <option value="">Select Target Employee</option>
              {employees
                .filter((e) => e.is_active)
                .map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.full_name} ({e.role})
                  </option>
                ))}
            </select>
            <input
              required
              value={transferReason}
              onChange={(e) => setTransferReason(e.target.value)}
              placeholder="Transfer reason (required)..."
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
            />
            <button
              onClick={handleTransfer}
              className="w-full py-2.5 rounded-xl bg-[#2563EB] text-white text-sm font-semibold"
            >
              Confirm Transfer
            </button>
          </div>
        </div>
      )}

      <SendWhatsAppModal
        open={waModalOpen}
        leadId={activeLead?.id || null}
        leadName={activeLead?.name || ""}
        onClose={() => setWaModalOpen(false)}
        onSent={() => {
          if (selectedLeadId) loadDetail(selectedLeadId);
          showToast("WhatsApp template sent!");
        }}
      />

      <BulkWhatsAppModal
        open={bulkWaModalOpen}
        initialLeads={leads
          .filter((l) => checkedIds.includes(l.id))
          .map((l) => ({ id: l.id, name: l.name, phone: l.phone }))}
        onClose={() => setBulkWaModalOpen(false)}
        onSent={(res) => {
          if (selectedLeadId) loadDetail(selectedLeadId);
          loadLeads();
          showToast(
            `Bulk sent to ${res.sent} lead(s)` +
              (res.skipped_blocked_or_optout ? ` • ${res.skipped_blocked_or_optout} skipped` : "") +
              (res.skipped_outside_24h ? ` • ${res.skipped_outside_24h} outside 24h` : "")
          );
        }}
      />
    </AppShell>
  );
}
