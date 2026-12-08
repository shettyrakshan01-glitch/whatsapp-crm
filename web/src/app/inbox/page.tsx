"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  Ban,
  Check,
  CheckCheck,
  Clock,
  FileText,
  IndianRupee,
  Info,
  Lock,
  Megaphone,
  Paperclip,
  PhoneCall,
  Search,
  Send,
  Sparkles,
  X,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { useDialer } from "@/components/DialerContext";
import { FormattedWhatsAppText } from "@/components/FormattedWhatsAppText";
import { BulkWhatsAppModal } from "@/components/modals/BulkWhatsAppModal";
import { SendWhatsAppModal } from "@/components/modals/SendWhatsAppModal";
import { apiFetch } from "@/lib/api";

export default function SharedWhatsAppInboxPage() {
  const { user, refreshCounts } = useAuth();
  const { startCall } = useDialer();
  const isAdminOrMgr = user?.role === "ADMIN" || user?.role === "MANAGER";

  const [convs, setConvs] = useState<any[]>([]);
  const [employees, setEmployees] = useState<any[]>([]);
  const [filterTab, setFilterTab] = useState<"all" | "unread" | "paid" | "blocked">("all");
  const [agentFilter, setAgentFilter] = useState("");
  const [search, setSearch] = useState("");
  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null);
  const [mobileChatOpen, setMobileChatOpen] = useState(false);
  const [chat, setChat] = useState<any>(null);
  const [infoOpen, setInfoOpen] = useState(false);

  const [replyText, setReplyText] = useState("");
  const [simReplyText, setSimReplyText] = useState("Please send me the brochure");
  const [tplModalOpen, setTplModalOpen] = useState(false);
  const [bulkModalOpen, setBulkModalOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 3000);
  };

  const loadConversations = useCallback(async () => {
    const params = new URLSearchParams({ filter: filterTab });
    if (search) params.set("search", search);
    if (agentFilter) params.set("assigned_to", agentFilter);
    const res = await apiFetch(`/whatsapp/conversations?${params.toString()}`);
    const items = res.items || [];
    setConvs(items);
    if (!selectedLeadId && items[0]) {
      setSelectedLeadId(items[0].lead_id);
    }
  }, [filterTab, search, agentFilter, selectedLeadId]);

  const loadChat = useCallback(async (leadId: string) => {
    const res = await apiFetch(`/whatsapp/conversations/${leadId}`);
    setChat(res);
    refreshCounts();
  }, [refreshCounts]);

  useEffect(() => {
    if (!user) return;
    loadConversations();
    if (isAdminOrMgr) {
      apiFetch("/employees").then(setEmployees).catch(() => {});
    }
  }, [user, loadConversations, isAdminOrMgr]);

  useEffect(() => {
    if (selectedLeadId) {
      loadChat(selectedLeadId).catch(() => setChat(null));
    }
  }, [selectedLeadId, loadChat]);

  const handleSendReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedLeadId || !replyText.trim()) return;
    setSending(true);
    try {
      await apiFetch("/whatsapp/send-reply", {
        method: "POST",
        body: JSON.stringify({
          lead_id: selectedLeadId,
          msg_type: "TEXT",
          text: replyText,
        }),
      });
      setReplyText("");
      await Promise.all([loadChat(selectedLeadId), loadConversations()]);
    } catch (err: any) {
      showToast(err.message || "Could not send reply");
    } finally {
      setSending(false);
    }
  };

  const handleMediaUpload = async (file: File) => {
    if (!selectedLeadId) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const up = await apiFetch("/whatsapp/media/upload", { method: "POST", body: fd });
      await apiFetch("/whatsapp/send-reply", {
        method: "POST",
        body: JSON.stringify({
          lead_id: selectedLeadId,
          msg_type: up.msg_type,
          media_url: up.media_url,
          media_filename: up.filename,
          text: up.filename,
        }),
      });
      await Promise.all([loadChat(selectedLeadId), loadConversations()]);
      showToast(`Sent ${up.msg_type}: ${up.filename}`);
    } catch (err: any) {
      showToast(err.message);
    }
  };

  const handleSimulateInbound = async () => {
    if (!selectedLeadId) return;
    const res = await apiFetch("/whatsapp/mock/simulate-inbound", {
      method: "POST",
      body: JSON.stringify({ lead_id: selectedLeadId, text: simReplyText }),
    });
    await Promise.all([loadChat(selectedLeadId), loadConversations()]);
    showToast(
      res.auto_reply_sent
        ? "Simulated reply + Auto-Responder sent"
        : "Simulated reply — 24h window is now open"
    );
  };

  const handleTogglePaid = async () => {
    if (!selectedLeadId) return;
    await apiFetch(`/whatsapp/leads/${selectedLeadId}/toggle-paid`, { method: "POST" });
    await Promise.all([loadChat(selectedLeadId), loadConversations()]);
  };

  const handleToggleBlock = async () => {
    if (!selectedLeadId) return;
    await apiFetch(`/whatsapp/leads/${selectedLeadId}/toggle-block`, { method: "POST" });
    await Promise.all([loadChat(selectedLeadId), loadConversations()]);
  };

  const handleToggleOptIn = async () => {
    if (!selectedLeadId) return;
    await apiFetch(`/whatsapp/leads/${selectedLeadId}/toggle-opt-in`, { method: "POST" });
    await Promise.all([loadChat(selectedLeadId), loadConversations()]);
  };

  const handleReassign = async (toUserId: string) => {
    if (!selectedLeadId || !toUserId) return;
    await apiFetch(`/whatsapp/conversations/${selectedLeadId}/reassign`, {
      method: "POST",
      body: JSON.stringify({ to_user_id: toUserId }),
    });
    await Promise.all([loadChat(selectedLeadId), loadConversations()]);
    showToast("Chat reassigned");
  };

  const renderStatusTick = (status: string) => {
    if (status === "READ") return <CheckCheck className="w-3.5 h-3.5 text-sky-300" />;
    if (status === "DELIVERED") return <CheckCheck className="w-3.5 h-3.5 text-blue-200" />;
    if (status === "FAILED") return <AlertCircle className="w-3.5 h-3.5 text-red-300" />;
    return <Check className="w-3.5 h-3.5 text-blue-200" />;
  };

  const formatRemaining = (sec: number) => {
    const hrs = Math.floor(sec / 3600);
    const mins = Math.floor((sec % 3600) / 60);
    return `${hrs}h ${mins}m left`;
  };

  const lead = chat?.lead;
  const isBlockedOrOptOut = lead && (lead.is_blocked || !lead.wa_opt_in);
  const windowOpen = Boolean(chat?.window_24h_open);

  return (
    <AppShell>
      {toast && (
        <div className="fixed bottom-5 left-1/2 -translate-x-1/2 z-50 px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold shadow-lg">
          {toast}
        </div>
      )}

      <div className="flex flex-col h-[calc(100vh-10.5rem)] lg:h-[calc(100vh-7.5rem)] gap-3 sm:gap-4">
        {/* Minimal Top Header */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-bold tracking-tight">WhatsApp Inbox</h2>

          <div className="flex items-center gap-2">
            {isAdminOrMgr && (
              <select
                value={agentFilter}
                onChange={(e) => setAgentFilter(e.target.value)}
                className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium"
              >
                <option value="">All Agents</option>
                {employees.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.full_name}
                  </option>
                ))}
              </select>
            )}
            <button
              onClick={() => setBulkModalOpen(true)}
              className="px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <Megaphone className="w-3.5 h-3.5" /> Bulk Message
            </button>
          </div>
        </div>

        {/* Clean 2-Pane Workspace (Mobile master/detail view) */}
        <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* LEFT: Clean Chat Directory */}
          <div
            className={`${
              mobileChatOpen ? "hidden lg:flex" : "flex"
            } lg:col-span-4 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm flex-col min-h-0`}
          >
            <div className="p-3.5 border-b border-slate-100 dark:border-slate-800 space-y-2.5">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search chats..."
                  className="w-full pl-8 pr-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs outline-none focus:ring-2 focus:ring-blue-500/30"
                />
              </div>
              <div className="flex gap-1">
                {(["all", "unread", "paid", "blocked"] as const).map((tab) => (
                  <button
                    key={tab}
                    onClick={() => setFilterTab(tab)}
                    className={`flex-1 py-1.5 rounded-lg text-[11px] font-semibold capitalize transition ${
                      filterTab === tab
                        ? "bg-[#2563EB] text-white"
                        : "text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
                    }`}
                  >
                    {tab}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex-1 overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800">
              {convs.map((c) => {
                const active = c.lead_id === selectedLeadId;
                return (
                  <div
                    key={c.lead_id}
                    onClick={() => {
                      setSelectedLeadId(c.lead_id);
                      setMobileChatOpen(true);
                    }}
                    className={`px-4 py-3.5 cursor-pointer transition ${
                      active
                        ? "bg-blue-50/70 dark:bg-blue-950/30 border-l-2 border-l-[#2563EB]"
                        : "hover:bg-slate-50/70 dark:hover:bg-slate-800/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-sm truncate dark:text-slate-100">{c.lead_name}</span>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {c.is_paid && (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-200/60 dark:border-emerald-500/25 text-[10px] font-bold">
                            PAID
                          </span>
                        )}
                        {c.is_blocked && (
                          <span className="px-1.5 py-0.5 rounded bg-red-50 dark:bg-red-500/15 text-red-700 dark:text-red-300 border border-red-200/60 dark:border-red-500/25 text-[10px] font-bold">
                            BLOCKED
                          </span>
                        )}
                        {c.unread_count > 0 && (
                          <span className="w-5 h-5 rounded-full bg-[#2563EB] text-white text-[10px] font-bold flex items-center justify-center">
                            {c.unread_count}
                          </span>
                        )}
                      </div>
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-400 truncate mt-1">
                      {c.last_message_preview}
                    </p>
                    <div className="flex items-center justify-between mt-1.5 text-[11px] text-slate-400">
                      <span>{c.assigned_agent_name}</span>
                      <span className={c.window_24h_open ? "text-emerald-600 dark:text-emerald-400 font-medium" : "text-amber-600 dark:text-amber-400 font-medium"}>
                        {c.window_24h_open ? "24h Open" : "Template Only"}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* MAIN CHAT WINDOW */}
          <div
            className={`${mobileChatOpen ? "flex" : "hidden lg:flex"} ${
              infoOpen ? "lg:col-span-5" : "lg:col-span-8"
            } bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm flex-col min-h-0 transition-all`}
          >
            {!lead ? (
              <div className="flex-1 flex items-center justify-center text-xs text-slate-400">
                Select a conversation to start messaging
              </div>
            ) : (
              <>
                <div className="px-3.5 sm:px-5 py-3 border-b border-slate-100 dark:border-slate-800 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <button
                      onClick={() => setMobileChatOpen(false)}
                      className="lg:hidden p-2 rounded-xl border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 shrink-0"
                      aria-label="Back to chats"
                    >
                      <ArrowLeft className="w-4 h-4" />
                    </button>
                    <div className="min-w-0 flex-1">
                      <div className="font-bold text-sm truncate">{lead.name}</div>
                      <div className="text-xs text-slate-500 dark:text-slate-400 truncate">{lead.phone}</div>
                    </div>
                  </div>
                  <div className="flex items-center justify-between sm:justify-end gap-2 shrink-0">
                    <span
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-semibold border whitespace-nowrap ${
                        windowOpen
                          ? "bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-200/60 dark:border-emerald-500/25"
                          : "bg-amber-50 dark:bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-200/60 dark:border-amber-500/25"
                      }`}
                    >
                      <Clock className="w-3 h-3" />
                      {windowOpen ? formatRemaining(chat.window_remaining_sec) : "24h Closed"}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <button
                        onClick={() => startCall({ leadId: lead.id })}
                        title="Call Lead"
                        className="p-2 rounded-xl border border-slate-200 dark:border-slate-700/80 hover:bg-slate-50 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
                      >
                        <PhoneCall className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => setTplModalOpen(true)}
                        className="px-3 py-2 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold whitespace-nowrap"
                      >
                        + Template
                      </button>
                      <button
                        onClick={() => setInfoOpen((v) => !v)}
                        title="Contact Info & Actions"
                        className={`p-2 rounded-xl border transition ${
                          infoOpen
                            ? "bg-blue-50 dark:bg-blue-500/15 border-blue-200 dark:border-blue-500/30 text-[#2563EB] dark:text-blue-300"
                            : "border-slate-200 dark:border-slate-700/80 text-slate-500 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800"
                        }`}
                      >
                        <Info className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                </div>

                {/* Clean Chat Stream */}
                <div className="flex-1 overflow-y-auto px-5 py-4 space-y-3 bg-slate-50/60 dark:bg-[#0D1526]">
                  {(chat?.messages || []).map((m: any) => {
                    const out = m.direction === "OUTBOUND";
                    return (
                      <div key={m.id} className={`flex ${out ? "justify-end" : "justify-start"}`}>
                        <div
                          className={`max-w-[78%] rounded-2xl px-4 py-2.5 text-xs shadow-sm space-y-1.5 ${
                            out
                              ? "bg-[#2563EB] dark:bg-[#1D4ED8] text-white rounded-br-sm"
                              : "bg-white dark:bg-[#1C2841] text-slate-800 dark:text-slate-100 rounded-bl-sm border border-slate-200/80 dark:border-slate-700/60"
                          }`}
                        >
                          {m.media_url && (
                            /\.(png|jpg|jpeg|webp|gif|svg|bmp|avif)$/i.test(m.media_url) ? (
                              <img
                                src={m.media_url}
                                alt={m.media_filename || "Image"}
                                className="rounded-xl w-full h-auto max-h-64 object-contain"
                              />
                            ) : /\.(mp4|webm|mov|m4v|mkv|avi)$/i.test(m.media_url) ? (
                              <video
                                controls
                                src={m.media_url}
                                className="rounded-xl w-full h-auto max-h-64 bg-black"
                              />
                            ) : (
                              <a
                                href={m.media_url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 underline text-[11px]"
                              >
                                <FileText className="w-3.5 h-3.5" /> {m.media_filename || "Media"}
                              </a>
                            )
                          )}
                          <p className="leading-relaxed">
                            <FormattedWhatsAppText text={m.content_text || ""} />
                          </p>
                          <div className="flex items-center justify-end gap-1.5 text-[10px] opacity-75">
                            {m.msg_type === "TEMPLATE" && <span>Template •</span>}
                            <span>
                              {new Date(m.created_at).toLocaleTimeString([], {
                                hour: "2-digit",
                                minute: "2-digit",
                              })}
                            </span>
                            {out && renderStatusTick(m.status)}
                          </div>
                          {m.status === "FAILED" && m.failure_reason && (
                            <div className="text-[10px] text-red-200 font-semibold">
                              Failed: {m.failure_reason}
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Single Clean Bottom Composer */}
                <div className="px-5 py-3.5 border-t border-slate-100 dark:border-slate-800 bg-white dark:bg-slate-900">
                  {isBlockedOrOptOut ? (
                    <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 text-red-700 text-xs font-semibold flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2">
                        <Ban className="w-4 h-4" />
                        {lead.is_blocked ? "Lead is Blocked (DND)." : "Lead opted out of WhatsApp."}
                      </span>
                      <button
                        onClick={() => setInfoOpen(true)}
                        className="underline text-[11px]"
                      >
                        Manage
                      </button>
                    </div>
                  ) : !windowOpen ? (
                    <div className="p-3 rounded-xl bg-amber-50/70 dark:bg-amber-950/30 border border-amber-200/80 text-amber-800 dark:text-amber-300 text-xs flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5">
                        <Lock className="w-3.5 h-3.5 shrink-0" />
                        24h window closed — send an approved template to message.
                      </span>
                      <button
                        onClick={() => setTplModalOpen(true)}
                        className="px-3 py-1.5 rounded-lg bg-[#2563EB] text-white font-semibold shrink-0"
                      >
                        Send Template
                      </button>
                    </div>
                  ) : (
                    <form onSubmit={handleSendReply} className="flex items-center gap-2">
                      <label className="p-2 rounded-xl border border-slate-200 dark:border-slate-700 cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800">
                        <Paperclip className="w-4 h-4 text-slate-500" />
                        <input
                          type="file"
                          accept="image/*,application/pdf,video/mp4"
                          className="hidden"
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) handleMediaUpload(f);
                          }}
                        />
                      </label>
                      <input
                        value={replyText}
                        onChange={(e) => setReplyText(e.target.value)}
                        placeholder="Type a message..."
                        className="flex-1 px-4 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs outline-none focus:ring-2 focus:ring-blue-500/20"
                      />
                      <button
                        disabled={sending}
                        className="px-4 py-2 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5"
                      >
                        <Send className="w-3.5 h-3.5" /> Send
                      </button>
                    </form>
                  )}
                </div>
              </>
            )}
          </div>

          {/* COLLAPSIBLE CONTACT INFO PANEL */}
          {infoOpen && lead && (
            <div className="lg:col-span-3 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm p-4 pb-16 space-y-4 overflow-y-auto">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-bold uppercase text-slate-400">Contact Info</span>
                <button onClick={() => setInfoOpen(false)} className="text-slate-400 hover:text-slate-600">
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div>
                <div className="text-base font-bold">{lead.name}</div>
                <div className="text-xs text-slate-500">{lead.phone}</div>
                <div className="text-xs text-slate-500 mt-1">Stage: <b>{lead.status_name}</b></div>
              </div>

              <button
                onClick={() => startCall({ leadId: lead.id })}
                className="w-full py-2 rounded-xl bg-[#2563EB] text-white text-xs font-semibold flex items-center justify-center gap-1.5"
              >
                <PhoneCall className="w-3.5 h-3.5" /> Call Lead
              </button>

              <div>
                <label className="block text-[11px] font-semibold text-slate-500 mb-1">
                  Assigned Agent
                </label>
                {isAdminOrMgr ? (
                  <select
                    value={lead.assigned_to || ""}
                    onChange={(e) => handleReassign(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
                  >
                    <option value="">Unassigned</option>
                    {employees
                      .filter((e) => e.is_active)
                      .map((e) => (
                        <option key={e.id} value={e.id}>
                          {e.full_name}
                        </option>
                      ))}
                  </select>
                ) : (
                  <div className="px-3 py-2 rounded-xl bg-slate-100 dark:bg-slate-800 text-xs font-medium">
                    {lead.assigned_agent_name}
                  </div>
                )}
              </div>

              <div className="space-y-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                <button
                  onClick={handleTogglePaid}
                  className={`w-full py-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5 border ${
                    lead.is_paid
                      ? "bg-emerald-50 dark:bg-emerald-500/15 border-emerald-200 dark:border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
                      : "border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800"
                  }`}
                >
                  <IndianRupee className="w-3.5 h-3.5" />
                  {lead.is_paid ? "Marked as Paid ✓" : "Mark Paid"}
                </button>

                <button
                  onClick={handleToggleBlock}
                  className={`w-full py-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5 border ${
                    lead.is_blocked
                      ? "bg-red-50 dark:bg-red-500/15 border-red-200 dark:border-red-500/30 text-red-700 dark:text-red-300"
                      : "border-slate-200 dark:border-slate-700 hover:bg-red-50 dark:hover:bg-red-950/30 text-red-600 dark:text-red-400"
                  }`}
                >
                  <Ban className="w-3.5 h-3.5" />
                  {lead.is_blocked ? "Unblock Lead" : "Block / DND"}
                </button>

                <button
                  onClick={handleToggleOptIn}
                  className="w-full py-2 rounded-xl border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800 text-xs font-medium"
                >
                  Consent: <b>{lead.wa_opt_in ? "Opted In" : "Opted Out"}</b>
                </button>
              </div>

              {/* Clean Test / Mock Simulator tucked neatly inside Info panel */}
              <div className="pt-3 border-t border-slate-100 dark:border-slate-800 space-y-2">
                <div className="text-[11px] font-semibold text-slate-400 flex items-center gap-1">
                  <Sparkles className="w-3 h-3 text-[#2563EB] dark:text-blue-400" /> Test Inbound Reply
                </div>
                <input
                  value={simReplyText}
                  onChange={(e) => setSimReplyText(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
                  placeholder="Simulate reply..."
                />
                <button
                  type="button"
                  onClick={handleSimulateInbound}
                  className="w-full py-1.5 rounded-lg bg-blue-50 dark:bg-blue-500/15 text-[#2563EB] dark:text-blue-300 text-xs font-semibold"
                >
                  Simulate Customer Reply
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      <SendWhatsAppModal
        open={tplModalOpen}
        leadId={lead?.id || null}
        leadName={lead?.name || ""}
        onClose={() => setTplModalOpen(false)}
        onSent={() => {
          if (selectedLeadId) loadChat(selectedLeadId);
          loadConversations();
        }}
      />

      <BulkWhatsAppModal
        open={bulkModalOpen}
        initialLeads={convs
          .filter((c) => !c.is_blocked)
          .slice(0, 10)
          .map((c) => ({ id: c.lead_id, name: c.lead_name, phone: c.phone }))}
        onClose={() => setBulkModalOpen(false)}
        onSent={(res) => {
          if (selectedLeadId) loadChat(selectedLeadId);
          loadConversations();
          showToast(
            `Bulk sent to ${res.sent} contact(s)` +
              (res.skipped_blocked_or_optout ? ` • ${res.skipped_blocked_or_optout} skipped` : "") +
              (res.skipped_outside_24h ? ` • ${res.skipped_outside_24h} outside 24h` : "")
          );
        }}
      />
    </AppShell>
  );
}
