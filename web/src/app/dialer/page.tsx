"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Clock,
  Delete,
  Lock,
  Mic,
  MicOff,
  Pause,
  PhoneCall,
  PhoneIncoming,
  PhoneMissed,
  PhoneOff,
  Play,
  Plus,
  Radio,
  Search,
  SkipForward,
  Smartphone,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { useDialer } from "@/components/DialerContext";
import { apiFetch } from "@/lib/api";

export default function DialerPage() {
  const { user } = useAuth();
  const {
    activeCall,
    pendingDisposition,
    elapsedSec,
    muted,
    onHold,
    toggleMute,
    toggleHold,
    startCall,
    adoptActiveCall,
    endCall,
    simulateEvent,
    simulateInboundCall,
    refreshPending,
  } = useDialer();

  const isAdmin = user?.role === "ADMIN";
  const isAdminOrMgr = user?.role === "ADMIN" || user?.role === "MANAGER";

  const [modeTab, setModeTab] = useState<"manual" | "auto">("manual");
  const [dialInput, setDialInput] = useState("");
  const [manualName, setManualName] = useState("");
  const [saveAsLead, setSaveAsLead] = useState(true);
  const [search, setSearch] = useState("");
  const [leads, setLeads] = useState<any[]>([]);
  const [recentCalls, setRecentCalls] = useState<any[]>([]);
  const [telSettings, setTelSettings] = useState<any>(null);
  const [callNote, setCallNote] = useState("");
  const [toast, setToast] = useState<string | null>(null);

  // Auto-Dialer Engine state
  const [dialerLists, setDialerLists] = useState<any[]>([]);
  const [dialerStages, setDialerStages] = useState<any[]>([]);
  const [selectedListId, setSelectedListId] = useState<string>("");
  const [queueData, setQueueData] = useState<any>(null);
  const [countdownInput, setCountdownInput] = useState<string>("8");
  const [countdownLeft, setCountdownLeft] = useState<number | null>(null);
  const [engineBusy, setEngineBusy] = useState(false);

  // Admin Dialer Configuration state
  const [allowManualKeypad, setAllowManualKeypad] = useState<boolean>(true);
  const [workStart, setWorkStart] = useState<string>("09:00");
  const [workEnd, setWorkEnd] = useState<string>("19:00");
  const [enforceHours, setEnforceHours] = useState<boolean>(false);
  const [configSaved, setConfigSaved] = useState<string | null>(null);

  // Optional CSV/Excel List Upload Modal
  const [createListOpen, setCreateListOpen] = useState(false);
  const [newListName, setNewListName] = useState("");
  const [newListStatus, setNewListStatus] = useState("all");
  const [newListFile, setNewListFile] = useState<File | null>(null);

  const dialingLockRef = useRef(false);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 3000);
  };

  useEffect(() => {
    if (typeof window !== "undefined") {
      const tab = new URLSearchParams(window.location.search).get("tab");
      if (tab === "auto") setModeTab("auto");
    }
  }, []);

  const loadData = useCallback(async () => {
    if (!user) return;
    const [lRes, cRes, sRes, adRes] = await Promise.all([
      apiFetch(`/leads?search=${encodeURIComponent(search)}&page_size=20`).catch(() => ({ items: [] })),
      apiFetch("/calls?limit=10").catch(() => ({ items: [] })),
      apiFetch("/telephony/settings").catch(() => null),
      apiFetch("/auto-dialer/lists").catch(() => ({ items: [], stages: [] })),
    ]);
    setLeads(lRes.items || []);
    setRecentCalls(cRes.items || []);
    if (sRes) {
      setTelSettings(sRes);
      setAllowManualKeypad(Boolean(sRes.manual_dialing_enabled));
      setWorkStart(sRes.working_hours?.start || "09:00");
      setWorkEnd(sRes.working_hours?.end || "19:00");
      setEnforceHours(Boolean(sRes.working_hours?.enabled));
    }
    const lists = adRes.items || [];
    const stages = adRes.stages || [];
    setDialerLists(lists);
    setDialerStages(stages);
    if (!selectedListId) {
      const activeOne = lists.find((l: any) => l.status === "ACTIVE" || l.status === "PAUSED");
      if (activeOne) setSelectedListId(activeOne.id);
    }
  }, [user, search, selectedListId]);

  const loadQueue = useCallback(async (id: string) => {
    if (!id) {
      setQueueData(null);
      return;
    }
    const res = await apiFetch(`/auto-dialer/lists/${id}`).catch(() => null);
    setQueueData(res);
    if (res?.list?.countdown_sec) {
      setCountdownInput(String(res.list.countdown_sec));
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData, activeCall, pendingDisposition]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const onDisposed = () => loadData();
    window.addEventListener("pulsedesk:call-disposed", onDisposed);
    return () => window.removeEventListener("pulsedesk:call-disposed", onDisposed);
  }, [loadData]);

  useEffect(() => {
    if (selectedListId) loadQueue(selectedListId);
  }, [selectedListId, activeCall, pendingDisposition, loadQueue]);

  const handleDialNext = useCallback(async () => {
    if (!selectedListId || dialingLockRef.current) return;
    dialingLockRef.current = true;
    setCountdownLeft(null);
    try {
      const res = await apiFetch(`/auto-dialer/lists/${selectedListId}/next`, {
        method: "POST",
      });
      if (res.completed) {
        showToast("Auto-Dialer queue completed!");
        await loadQueue(selectedListId);
        await loadData();
      } else {
        const useSimMode = (telSettings?.calling_mode || user?.calling_mode) === "SIM";
        adoptActiveCall(
          {
            call_id: res.call_id,
            lead_id: res.lead_id,
            lead_name: res.lead_name,
            phone: res.phone,
            calling_mode: useSimMode ? "SIM" : res.calling_mode,
            provider: res.provider,
            status: res.status,
            virtual_number: res.virtual_number,
          },
          { launchSimDialer: useSimMode }
        );
        await loadQueue(selectedListId);
      }
    } catch (err: any) {
      await refreshPending();
      if (selectedListId) {
        await apiFetch(`/auto-dialer/lists/${selectedListId}/state`, {
          method: "PATCH",
          body: JSON.stringify({ status: "PAUSED" }),
        }).catch(() => {});
        await loadQueue(selectedListId);
      }
      showToast(err.message || "Could not advance Auto-Dialer");
    } finally {
      dialingLockRef.current = false;
    }
  }, [selectedListId, adoptActiveCall, loadQueue, loadData, refreshPending]);

  // Progressive Mode automatic countdown timer
  const isQueueActive = queueData?.list?.status === "ACTIVE";
  const nextQueuedItem = (queueData?.items || []).find((i: any) => i.state === "QUEUED");

  useEffect(() => {
    if (
      modeTab !== "auto" ||
      !isQueueActive ||
      queueData?.list?.mode !== "PROGRESSIVE" ||
      activeCall ||
      pendingDisposition ||
      !nextQueuedItem
    ) {
      setCountdownLeft(null);
      return;
    }

    const parsedDelay = Math.max(1, Math.min(120, Number(countdownInput) || 8));
    const delay = Math.max(1, Number(queueData?.list?.countdown_sec || parsedDelay));
    setCountdownLeft(delay);

    const interval = setInterval(() => {
      setCountdownLeft((prev) => {
        if (prev === null) return null;
        if (prev <= 1) {
          clearInterval(interval);
          handleDialNext();
          return null;
        }
        return prev - 1;
      });
    }, 1000);

    return () => clearInterval(interval);
  }, [
    modeTab,
    isQueueActive,
    queueData?.list?.mode,
    queueData?.list?.countdown_sec,
    activeCall,
    pendingDisposition,
    nextQueuedItem?.id,
    countdownInput,
    handleDialNext,
  ]);

  const formatTimer = (sec: number) => {
    const m = String(Math.floor(sec / 60)).padStart(2, "0");
    const s = String(sec % 60).padStart(2, "0");
    return `${m}:${s}`;
  };

  const handleSaveCallNote = async () => {
    if (!activeCall?.lead_id || !callNote.trim()) return;
    await apiFetch(`/leads/${activeCall.lead_id}/notes`, {
      method: "POST",
      body: JSON.stringify({ note: callNote }),
    });
    setCallNote("");
    showToast("Note saved to lead timeline");
  };

  const getParsedCountdown = () => Math.max(1, Math.min(120, Number(countdownInput) || 8));

  const handleStartCampaign = async () => {
    setEngineBusy(true);
    try {
      const delay = getParsedCountdown();
      const fd = new FormData();
      fd.append("name", `Auto-Dialer Campaign (${delay}s)`);
      fd.append("target_stage_slug", "all");
      fd.append("mode", "PROGRESSIVE");
      fd.append("countdown_sec", String(delay));
      fd.append("auto_start", "true");

      const created = await apiFetch("/auto-dialer/lists", { method: "POST", body: fd });
      setSelectedListId(created.id);
      await loadData();
      await loadQueue(created.id);
      showToast(`Campaign started (${created.total_count} leads queued)`);
    } catch (err: any) {
      showToast(err.message || "Could not start campaign");
    } finally {
      setEngineBusy(false);
    }
  };

  const handleToggleListState = async (status: "ACTIVE" | "PAUSED" | "COMPLETED") => {
    if (!selectedListId) return;
    await apiFetch(`/auto-dialer/lists/${selectedListId}/state`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
    setCountdownLeft(null);
    await loadQueue(selectedListId);
    await loadData();
    if (status === "COMPLETED") {
      setSelectedListId("");
      setQueueData(null);
    }
  };

  const handleSkipItem = async (itemId: string) => {
    await apiFetch(`/auto-dialer/items/${itemId}/skip`, { method: "POST" });
    if (selectedListId) await loadQueue(selectedListId);
  };

  const handleCreateAutoList = async (e: React.FormEvent) => {
    e.preventDefault();
    const fd = new FormData();
    fd.append("name", newListName);
    fd.append("target_stage_slug", newListStatus);
    fd.append("mode", "PROGRESSIVE");
    fd.append("countdown_sec", String(getParsedCountdown()));
    fd.append("auto_start", "true");
    if (newListFile) fd.append("file", newListFile);
    const created = await apiFetch("/auto-dialer/lists", { method: "POST", body: fd });
    setCreateListOpen(false);
    setNewListName("");
    setNewListFile(null);
    setSelectedListId(created.id);
    await loadData();
    await loadQueue(created.id);
    showToast(`Auto-Dialer campaign '${created.name}' started (${created.total_count} leads)`);
  };

  const persistAdminDialerConfig = async (updates: {
    manual_dialing_enabled?: boolean;
    working_hours?: { enabled: boolean; start: string; end: string };
  }) => {
    if (!isAdmin) return;
    try {
      await apiFetch("/telephony/settings", {
        method: "PATCH",
        body: JSON.stringify(updates),
      });
      setConfigSaved("Saved");
      setTimeout(() => setConfigSaved(null), 2000);
      const fresh = await apiFetch("/telephony/settings").catch(() => null);
      if (fresh) setTelSettings(fresh);
      if (selectedListId) loadQueue(selectedListId);
    } catch (err: any) {
      showToast(err.message || "Failed to update Admin dialer configuration");
    }
  };

  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#"];
  const sessionList = queueData?.list;
  const sessionActiveOrPaused =
    sessionList && (sessionList.status === "ACTIVE" || sessionList.status === "PAUSED");
  const totalQueuedCount = sessionList?.total_count || 0;
  const completedCount = sessionList?.completed_count || 0;
  const progressPct =
    totalQueuedCount > 0 ? Math.min(100, Math.round((completedCount / totalQueuedCount) * 100)) : 0;

  const statusPill = () => {
    if (countdownLeft !== null) {
      return {
        label: `Dialing in ${countdownLeft}s`,
        cls: "bg-blue-100 text-[#2563EB]",
      };
    }
    if (sessionList?.status === "ACTIVE") {
      return { label: "Running", cls: "bg-emerald-100 text-emerald-700" };
    }
    if (sessionList?.status === "PAUSED") {
      return { label: "Paused", cls: "bg-amber-100 text-amber-800" };
    }
    if (sessionList?.status === "COMPLETED") {
      return { label: "Completed", cls: "bg-slate-200 text-slate-700" };
    }
    return { label: "Idle", cls: "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300" };
  };
  const pill = statusPill();

  return (
    <AppShell>
      {toast && (
        <div className="fixed top-20 right-6 z-50 px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold shadow-lg">
          {toast}
        </div>
      )}

      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold">Telecalling Dialer &amp; Auto-Dialer</h2>
            <p className="text-xs text-slate-500">
              Mode: <b>{telSettings?.calling_mode || user?.calling_mode}</b> • Provider:{" "}
              <b>{telSettings?.provider || "MOCK"}</b> • Virtual Caller ID:{" "}
              <b>{telSettings?.virtual_number || "+918045678900"}</b>
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            <div className="flex rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-1 text-xs font-semibold">
              <button
                onClick={() => setModeTab("manual")}
                className={`px-3 py-1.5 rounded-lg ${modeTab === "manual" ? "bg-[#2563EB] text-white" : "text-slate-500"}`}
              >
                Manual Dialer
              </button>
              <button
                onClick={() => setModeTab("auto")}
                className={`px-3 py-1.5 rounded-lg ${modeTab === "auto" ? "bg-[#2563EB] text-white" : "text-slate-500"}`}
              >
                Auto-Dialer Engine
              </button>
            </div>
            <button
              onClick={() => simulateInboundCall("9876543210", false)}
              className="px-3 py-2 rounded-xl bg-blue-50 dark:bg-blue-950 text-[#2563EB] text-xs font-semibold flex items-center gap-1.5 border border-blue-200 dark:border-blue-800"
            >
              <PhoneIncoming className="w-3.5 h-3.5" /> Incoming Call
            </button>
            <button
              onClick={() => simulateInboundCall("9876543210", true)}
              className="px-3 py-2 rounded-xl bg-amber-50 text-amber-800 text-xs font-semibold flex items-center gap-1.5 border border-amber-200"
            >
              <PhoneMissed className="w-3.5 h-3.5" /> Missed Alert
            </button>
          </div>
        </div>

        {/* AUTO-DIALER ENGINE VIEW (Full-Width Admin-Controlled Runner) */}
        {modeTab === "auto" && (
          <div className="bg-white dark:bg-slate-900 rounded-2xl p-6 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-6">
            {/* Header */}
            <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-slate-100 dark:border-slate-800">
              <div>
                <h3 className="text-lg font-bold tracking-tight">Auto-Dialer Engine</h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Automatic dialer campaign runner with configurable countdown delay
                </p>
              </div>
              <div className="flex items-center gap-2">
                {isAdminOrMgr && (
                  <button
                    onClick={() => setCreateListOpen(true)}
                    className="px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800 inline-flex items-center gap-1"
                  >
                    <Plus className="w-3.5 h-3.5" /> Upload CSV / Excel
                  </button>
                )}
                <span className={`px-3.5 py-1 rounded-full text-xs font-semibold ${pill.cls}`}>
                  {pill.label}
                </span>
              </div>
            </div>

            {/* Row 1: Countdown Delay only */}
            <div className="max-w-xs">
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
                Countdown Delay (sec)
              </label>
              <input
                type="number"
                min={1}
                max={120}
                value={countdownInput}
                disabled={!isAdminOrMgr}
                onChange={(e) => setCountdownInput(e.target.value)}
                onBlur={async () => {
                  const clamped = getParsedCountdown();
                  setCountdownInput(String(clamped));
                  if (isAdminOrMgr && selectedListId && sessionActiveOrPaused) {
                    await apiFetch(`/auto-dialer/lists/${selectedListId}/state`, {
                      method: "PATCH",
                      body: JSON.stringify({ countdown_sec: clamped }),
                    }).catch(() => {});
                    await loadQueue(selectedListId);
                  }
                }}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm disabled:opacity-60"
              />
            </div>

            {/* Row 2: Start Campaign / Active Runner Controls */}
            <div className="flex flex-wrap items-center gap-3">
              {!sessionActiveOrPaused ? (
                <button
                  onClick={handleStartCampaign}
                  disabled={engineBusy || !isAdminOrMgr}
                  title={!isAdminOrMgr ? "Only Admin / Manager can start campaigns" : undefined}
                  className="px-6 py-2.5 rounded-full bg-[#2563EB] hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-semibold inline-flex items-center gap-2 shadow-lg shadow-blue-500/25 transition"
                >
                  <Play className="w-4 h-4" />
                  {engineBusy ? "Starting..." : "Start Campaign"}
                </button>
              ) : (
                <>
                  <button
                    onClick={handleDialNext}
                    disabled={Boolean(activeCall) || !nextQueuedItem}
                    className="px-6 py-2.5 rounded-full bg-[#2563EB] hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-semibold inline-flex items-center gap-2 shadow-md shadow-blue-500/20"
                  >
                    <Play className="w-4 h-4" />
                    {sessionList.mode === "PREVIEW" ? "Confirm & Dial Next" : "Dial Next Now"}
                  </button>
                  {isAdminOrMgr && (
                    <>
                      <button
                        onClick={() =>
                          handleToggleListState(
                            sessionList.status === "ACTIVE" ? "PAUSED" : "ACTIVE"
                          )
                        }
                        className="px-4 py-2.5 rounded-full border border-slate-300 dark:border-slate-700 text-xs font-semibold inline-flex items-center gap-1.5"
                      >
                        {sessionList.status === "ACTIVE" ? (
                          <>
                            <Pause className="w-3.5 h-3.5" /> Pause
                          </>
                        ) : (
                          <>
                            <Play className="w-3.5 h-3.5" /> Resume
                          </>
                        )}
                      </button>
                      <button
                        onClick={() => handleToggleListState("COMPLETED")}
                        className="px-4 py-2.5 rounded-full border border-red-200 text-red-600 text-xs font-semibold inline-flex items-center gap-1.5 hover:bg-red-50"
                      >
                        <Square className="w-3.5 h-3.5" /> Stop Session
                      </button>
                    </>
                  )}
                </>
              )}

              {dialerLists.length > 0 && (
                <select
                  value={selectedListId}
                  onChange={(e) => setSelectedListId(e.target.value)}
                  className="ml-auto px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs font-medium"
                >
                  <option value="">Select Existing Campaign ({dialerLists.length})</option>
                  {dialerLists.map((dl) => (
                    <option key={dl.id} value={dl.id}>
                      {dl.name} ({dl.completed_count}/{dl.total_count}) — {dl.status}
                    </option>
                  ))}
                </select>
              )}
            </div>

            {/* Preview / Countdown Prompt when Active */}
            {sessionActiveOrPaused && nextQueuedItem && !activeCall && (
              <div className="p-4 rounded-xl bg-blue-50/70 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-900 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="text-[11px] font-bold uppercase text-[#2563EB]">
                    {sessionList.mode === "PREVIEW"
                      ? "Preview Mode — Confirm Next Lead"
                      : countdownLeft !== null
                      ? `Progressive Auto-Dialing in ${countdownLeft}s...`
                      : "Next Queued Lead"}
                  </div>
                  <div className="text-sm font-bold mt-0.5">
                    #{nextQueuedItem.position} {nextQueuedItem.lead_name}{" "}
                    <span className="font-normal text-slate-500">
                      ({nextQueuedItem.phone}) • {nextQueuedItem.status_name}
                    </span>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={handleDialNext}
                    className="px-4 py-2 rounded-xl bg-[#2563EB] text-white text-xs font-semibold inline-flex items-center gap-1.5"
                  >
                    <PhoneCall className="w-3.5 h-3.5" /> Call Now
                  </button>
                  <button
                    onClick={() => handleSkipItem(nextQueuedItem.id)}
                    className="px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-semibold inline-flex items-center gap-1"
                  >
                    <SkipForward className="w-3.5 h-3.5" /> Skip
                  </button>
                </div>
              </div>
            )}

            {/* Row 3: Queue Progress Box */}
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-950/40 p-4 space-y-3">
              <div className="flex items-center justify-between text-xs font-semibold">
                <span className="text-slate-600 dark:text-slate-300">Queue Progress:</span>
                <span>
                  {completedCount} / {totalQueuedCount} Leads
                </span>
              </div>
              <div className="w-full h-2.5 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-[#2563EB] rounded-full transition-all"
                  style={{ width: `${progressPct}%` }}
                />
              </div>

              {!queueData ? (
                <div className="text-xs text-slate-500 pt-1">
                  No active auto-dialer session.
                </div>
              ) : (
                <div className="space-y-3 pt-1">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                    <span>
                      Campaign: <b>{queueData.list.name}</b> • Calls Today:{" "}
                      <b>
                        {queueData.limits.calls_today} / {queueData.limits.daily_dialer_limit}
                      </b>
                    </span>
                    <span>
                      Working Hours:{" "}
                      <b
                        className={
                          queueData.limits.within_working_hours
                            ? "text-emerald-600"
                            : "text-red-600"
                        }
                      >
                        {queueData.limits.within_working_hours ? "Open" : "Closed"}
                      </b>
                    </span>
                  </div>

                  <div className="max-h-48 overflow-y-auto divide-y divide-slate-200/70 dark:divide-slate-800 text-xs bg-white dark:bg-slate-900 rounded-xl border border-slate-200/80 dark:border-slate-800 px-3">
                    {(queueData.items || []).map((item: any) => (
                      <div key={item.id} className="py-2 flex items-center justify-between gap-2">
                        <div>
                          <span className="font-semibold">
                            #{item.position} {item.lead_name}
                          </span>{" "}
                          <span className="text-slate-400">
                            ({item.phone}) • {item.status_name}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                              item.state === "DONE"
                                ? "bg-emerald-100 text-emerald-700"
                                : item.state === "SKIPPED"
                                ? "bg-slate-200 text-slate-600"
                                : "bg-blue-50 text-[#2563EB]"
                            }`}
                          >
                            {item.state}
                          </span>
                          {item.state === "QUEUED" && (
                            <button
                              onClick={() => handleSkipItem(item.id)}
                              title="Skip"
                              className="p-1 rounded-lg hover:bg-slate-100 text-slate-500"
                            >
                              <SkipForward className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* Row 4: ADMIN DIALER CONFIGURATION */}
            <div className="pt-5 border-t border-slate-200 dark:border-slate-800 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-bold tracking-wider uppercase text-slate-500">
                  ADMIN DIALER CONFIGURATION
                </span>
                <div className="flex items-center gap-3 text-xs">
                  {isAdmin ? (
                    <>
                      <label className="inline-flex items-center gap-1.5 text-slate-600 dark:text-slate-300 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={enforceHours}
                          onChange={(e) => {
                            const next = e.target.checked;
                            setEnforceHours(next);
                            persistAdminDialerConfig({
                              working_hours: {
                                enabled: next,
                                start: workStart,
                                end: workEnd,
                              },
                            });
                          }}
                        />
                        Enforce Working Hours
                      </label>
                      {configSaved && (
                        <span className="inline-flex items-center gap-1 text-emerald-600 font-semibold">
                          <CheckCircle2 className="w-3.5 h-3.5" /> {configSaved}
                        </span>
                      )}
                    </>
                  ) : (
                    <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-500 font-semibold text-[11px]">
                      <Lock className="w-3 h-3" /> Admin Controlled
                    </span>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
                <label
                  className={`flex items-center gap-2.5 pb-2.5 text-sm font-medium ${
                    isAdmin ? "cursor-pointer" : "opacity-60 cursor-not-allowed"
                  }`}
                >
                  <input
                    type="checkbox"
                    disabled={!isAdmin}
                    checked={allowManualKeypad}
                    onChange={(e) => {
                      const next = e.target.checked;
                      setAllowManualKeypad(next);
                      persistAdminDialerConfig({ manual_dialing_enabled: next });
                    }}
                    className="w-4 h-4 rounded border-slate-300 text-[#2563EB]"
                  />
                  Allow Manual Keypad Dialing
                </label>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
                    Working Hours Start
                  </label>
                  <div className="relative">
                    <input
                      type="time"
                      disabled={!isAdmin}
                      value={workStart}
                      onChange={(e) => {
                        const val = e.target.value;
                        setWorkStart(val);
                        persistAdminDialerConfig({
                          working_hours: {
                            enabled: enforceHours,
                            start: val,
                            end: workEnd,
                          },
                        });
                      }}
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm disabled:opacity-60"
                    />
                    <Clock className="w-4 h-4 text-slate-400 absolute right-3 top-3 pointer-events-none" />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
                    Working Hours End
                  </label>
                  <div className="relative">
                    <input
                      type="time"
                      disabled={!isAdmin}
                      value={workEnd}
                      onChange={(e) => {
                        const val = e.target.value;
                        setWorkEnd(val);
                        persistAdminDialerConfig({
                          working_hours: {
                            enabled: enforceHours,
                            start: workStart,
                            end: val,
                          },
                        });
                      }}
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm disabled:opacity-60"
                    />
                    <Clock className="w-4 h-4 text-slate-400 absolute right-3 top-3 pointer-events-none" />
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* LEFT PANEL: Manual Dialpad (shown in Manual mode) */}
          {modeTab === "manual" && (
            <div className="lg:col-span-5 space-y-5">
              <div className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase text-slate-400">Manual Dialpad</span>
                  {telSettings && !telSettings.manual_dialing_enabled && (
                    <span className="text-[11px] px-2 py-0.5 rounded-full bg-red-100 text-red-700 font-semibold">
                      Disabled by Admin
                    </span>
                  )}
                </div>

                <div className="space-y-2">
                  <input
                    value={manualName}
                    onChange={(e) => setManualName(e.target.value)}
                    placeholder="Contact Name (optional)"
                    disabled={telSettings && !telSettings.manual_dialing_enabled && user?.role === "AGENT"}
                    className="w-full px-3.5 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-sm"
                  />
                  <div className="flex items-center gap-2">
                    <input
                      value={dialInput}
                      onChange={(e) => setDialInput(e.target.value)}
                      placeholder="+91 98765 43210"
                      disabled={telSettings && !telSettings.manual_dialing_enabled && user?.role === "AGENT"}
                      className="flex-1 px-4 py-3 rounded-xl border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-lg font-mono tracking-wider text-center"
                    />
                    {dialInput && (
                      <button
                        onClick={() => setDialInput((d) => d.slice(0, -1))}
                        className="p-3 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-600"
                      >
                        <Delete className="w-5 h-5" />
                      </button>
                    )}
                  </div>
                  <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={saveAsLead}
                      onChange={(e) => setSaveAsLead(e.target.checked)}
                    />
                    Save contact as CRM Lead (when name is entered)
                  </label>
                </div>

                <div className="grid grid-cols-3 gap-2.5">
                  {keys.map((k) => (
                    <button
                      key={k}
                      disabled={telSettings && !telSettings.manual_dialing_enabled && user?.role === "AGENT"}
                      onClick={() => setDialInput((d) => d + k)}
                      className="py-3 rounded-xl bg-slate-50 dark:bg-slate-800 hover:bg-blue-50 dark:hover:bg-blue-950 disabled:opacity-50 text-base font-bold transition"
                    >
                      {k}
                    </button>
                  ))}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <button
                    onClick={() =>
                      dialInput &&
                      startCall({
                        phone: dialInput,
                        name: manualName.trim() || undefined,
                        saveAsLead,
                        viaSim: true,
                      })
                    }
                    disabled={
                      !dialInput ||
                      Boolean(activeCall) ||
                      (telSettings && !telSettings.manual_dialing_enabled && user?.role === "AGENT")
                    }
                    className="w-full py-3 px-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm font-semibold flex items-center justify-center gap-2 shadow-sm"
                  >
                    <Smartphone className="w-4 h-4 shrink-0" /> Call via SIM
                  </button>
                  <button
                    onClick={() =>
                      dialInput &&
                      startCall({
                        phone: dialInput,
                        name: manualName.trim() || undefined,
                        saveAsLead,
                        viaSim: false,
                      })
                    }
                    disabled={
                      !dialInput ||
                      Boolean(activeCall) ||
                      (telSettings && !telSettings.manual_dialing_enabled && user?.role === "AGENT")
                    }
                    className="w-full py-3 px-3 rounded-xl bg-[#2563EB] hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-semibold flex items-center justify-center gap-2 shadow-sm"
                  >
                    <PhoneCall className="w-4 h-4 shrink-0" /> Virtual Call
                  </button>
                </div>
              </div>

              <div className="bg-white dark:bg-slate-900 rounded-2xl p-4 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-3">
                <div className="relative">
                  <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                  <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search leads to dial..."
                    className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
                  />
                </div>
                <div className="max-h-60 overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800">
                  {leads.map((l) => (
                    <div key={l.id} className="py-2.5 flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="text-xs font-semibold truncate">{l.name}</div>
                        <div className="text-[11px] text-slate-500">
                          {l.phone} • {l.status_name}
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          onClick={() => startCall({ leadId: l.id, viaSim: true })}
                          disabled={Boolean(activeCall)}
                          title="Call via Phone SIM"
                          className="px-2.5 py-1.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/50 hover:bg-emerald-600 text-emerald-700 dark:text-emerald-300 hover:text-white text-xs font-semibold flex items-center gap-1 transition"
                        >
                          <Smartphone className="w-3.5 h-3.5" /> SIM
                        </button>
                        <button
                          onClick={() => startCall({ leadId: l.id })}
                          disabled={Boolean(activeCall)}
                          className="px-3 py-1.5 rounded-xl bg-blue-50 dark:bg-blue-950/50 hover:bg-[#2563EB] text-[#2563EB] hover:text-white text-xs font-semibold flex items-center gap-1 transition"
                        >
                          <PhoneCall className="w-3.5 h-3.5" /> Call
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* RIGHT / BOTTOM PANEL: Active Call Screen + Recent Calls */}
          <div className={modeTab === "manual" ? "lg:col-span-7 space-y-5" : "lg:col-span-12 grid grid-cols-1 lg:grid-cols-12 gap-5"}>
            <div className={`${modeTab === "auto" ? "lg:col-span-7" : ""} bg-white dark:bg-slate-900 rounded-2xl p-6 border border-slate-200/80 dark:border-slate-800 shadow-sm`}>
              {activeCall ? (
                <div className="space-y-5">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2.5">
                      <span className="w-3 h-3 rounded-full bg-emerald-500 animate-ping" />
                      <span className="text-xs font-bold uppercase text-[#2563EB]">
                        Active {activeCall.calling_mode} Call • {activeCall.status}
                      </span>
                    </div>
                    <span className="text-2xl font-mono font-bold">{formatTimer(elapsedSec)}</span>
                  </div>

                  <div className="p-4 rounded-2xl bg-[#EFF6FF] dark:bg-blue-950/40 border border-blue-200 dark:border-blue-900">
                    <div className="text-lg font-bold">{activeCall.lead_name}</div>
                    <div className="text-sm text-slate-600 dark:text-slate-300">
                      {activeCall.phone} • Caller ID: {activeCall.virtual_number}
                    </div>
                  </div>

                  <div className="grid grid-cols-3 gap-3">
                    <button
                      onClick={toggleMute}
                      className={`py-3 rounded-xl border text-xs font-semibold flex items-center justify-center gap-1.5 ${
                        muted ? "bg-amber-100 border-amber-300 text-amber-800" : "border-slate-300"
                      }`}
                    >
                      {muted ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
                      {muted ? "Unmute" : "Mute"}
                    </button>
                    <button
                      onClick={toggleHold}
                      className={`py-3 rounded-xl border text-xs font-semibold flex items-center justify-center gap-1.5 ${
                        onHold ? "bg-amber-100 border-amber-300 text-amber-800" : "border-slate-300"
                      }`}
                    >
                      {onHold ? <Play className="w-4 h-4" /> : <Pause className="w-4 h-4" />}
                      {onHold ? "Resume" : "Hold"}
                    </button>
                    <button
                      onClick={endCall}
                      className="py-3 rounded-xl bg-red-600 hover:bg-red-700 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
                    >
                      <PhoneOff className="w-4 h-4" /> End Call
                    </button>
                  </div>

                  {activeCall.lead_id && (
                    <div className="flex gap-2">
                      <input
                        value={callNote}
                        onChange={(e) => setCallNote(e.target.value)}
                        placeholder="Take notes during call..."
                        className="flex-1 px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 text-xs"
                      />
                      <button
                        onClick={handleSaveCallNote}
                        className="px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold"
                      >
                        Save Note
                      </button>
                    </div>
                  )}

                  <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-800 space-y-2">
                    <div className="text-[11px] font-bold uppercase text-slate-500 flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5 text-[#2563EB]" /> Mock Telephony Webhook Simulator
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        onClick={() => simulateEvent("CONNECTED")}
                        className="px-3 py-1.5 rounded-lg bg-emerald-100 text-emerald-800 text-xs font-semibold"
                      >
                        Simulate Lead Answered
                      </button>
                      <button
                        onClick={() => simulateEvent("COMPLETED")}
                        className="px-3 py-1.5 rounded-lg bg-blue-100 text-blue-800 text-xs font-semibold"
                      >
                        Complete + Generate Recording
                      </button>
                      <button
                        onClick={() => simulateEvent("MISSED")}
                        className="px-3 py-1.5 rounded-lg bg-red-100 text-red-800 text-xs font-semibold"
                      >
                        Simulate Missed
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="py-10 text-center space-y-2">
                  <div className="w-12 h-12 rounded-2xl bg-blue-50 dark:bg-blue-950 text-[#2563EB] flex items-center justify-center mx-auto">
                    <Radio className="w-6 h-6" />
                  </div>
                  <h3 className="font-semibold text-base">Ready to Dial</h3>
                  <p className="text-xs text-slate-500 max-w-md mx-auto">
                    Use Manual Dialer or launch an Admin-configured Preview / Progressive campaign in Auto-Dialer Engine with working-hour and daily-limit enforcement.
                  </p>
                </div>
              )}
            </div>

            <div className={`${modeTab === "auto" ? "lg:col-span-5" : ""} bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-3`}>
              <h3 className="text-sm font-semibold">Recent Calls</h3>
              <div className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
                {recentCalls.map((c) => (
                  <div key={c.id} className="py-2.5 flex items-center justify-between">
                    <div>
                      <span className="font-semibold">{c.lead_name}</span>{" "}
                      <span className="text-slate-400">({c.phone})</span>
                      <div className="text-[11px] text-slate-400">
                        {c.direction} • {c.status} • {c.duration_sec}s • {c.disposition_code || "Pending"}
                      </div>
                    </div>
                    <span className="px-2 py-0.5 rounded-full bg-blue-50 text-[#2563EB] font-semibold text-[10px]">
                      {c.calling_mode}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>

      {createListOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <form
            onSubmit={handleCreateAutoList}
            className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-3 shadow-xl border border-slate-200 dark:border-slate-800"
          >
            <div className="flex justify-between items-center">
              <h3 className="font-bold">Upload Auto-Dialer List</h3>
              <button type="button" onClick={() => setCreateListOpen(false)}><X className="w-4 h-4" /></button>
            </div>
            <input required placeholder="Campaign / List Name" value={newListName} onChange={(e) => setNewListName(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm" />
            <select value={newListStatus} onChange={(e) => setNewListStatus(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm">
              <option value="all">All Assigned Leads</option>
              {dialerStages.map((s) => (
                <option key={s.id} value={s.slug}>
                  {s.name}
                </option>
              ))}
            </select>
            <div className="text-xs text-slate-500">
              Or upload Excel/CSV list:
              <input type="file" accept=".xlsx,.csv" onChange={(e) => setNewListFile(e.target.files?.[0] || null)} className="mt-1 block w-full text-xs" />
            </div>
            <button className="w-full py-2.5 rounded-xl bg-[#2563EB] text-white text-sm font-semibold">
              Create &amp; Start Campaign
            </button>
          </form>
        </div>
      )}
    </AppShell>
  );
}
