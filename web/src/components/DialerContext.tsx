"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  Mic,
  MicOff,
  Pause,
  Phone,
  PhoneCall,
  PhoneIncoming,
  PhoneOff,
  Play,
  Radio,
  Smartphone,
  UserPlus,
  X,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { apiFetch, getStoredToken } from "@/lib/api";

interface ActiveCallState {
  call_id: string;
  lead_id: string | null;
  lead_name: string;
  phone: string;
  dial_phone?: string;
  calling_mode: string;
  provider: string;
  status: string;
  virtual_number?: string;
}

interface PendingDispositionState {
  call_id: string;
  lead_id: string | null;
  lead_name: string;
  phone: string;
  status: string;
  calling_mode: string;
  duration_sec: number;
}

interface IncomingPopupState {
  call_id: string;
  lead_id: string | null;
  lead_name: string;
  phone: string;
  status: string;
  last_note: string;
  call_status: string;
}

interface DialerContextValue {
  activeCall: ActiveCallState | null;
  pendingDisposition: PendingDispositionState | null;
  incomingPopup: IncomingPopupState | null;
  elapsedSec: number;
  muted: boolean;
  onHold: boolean;
  toggleMute: () => void;
  toggleHold: () => void;
  startCall: (opts: {
    leadId?: string;
    phone?: string;
    name?: string;
    saveAsLead?: boolean;
    viaSim?: boolean;
  }) => Promise<void>;
  adoptActiveCall: (call: ActiveCallState, opts?: { launchSimDialer?: boolean }) => void;
  endCall: () => Promise<void>;
  simulateEvent: (event: "CONNECTED" | "COMPLETED" | "MISSED") => Promise<void>;
  simulateInboundCall: (phone?: string, missed?: boolean) => Promise<void>;
  dismissIncoming: () => void;
  refreshPending: () => Promise<void>;
  dialerError: string | null;
  clearDialerError: () => void;
}

const DialerContext = createContext<DialerContextValue | null>(null);
const ACTIVE_SIM_CALL_KEY = "pd_active_sim_call";

interface StoredSimCall {
  call_id: string;
  lead_id: string | null;
  lead_name: string;
  phone: string;
  calling_mode: string;
  started_at: number;
}

function readStoredSimCall(): StoredSimCall | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(ACTIVE_SIM_CALL_KEY);
    return raw ? (JSON.parse(raw) as StoredSimCall) : null;
  } catch {
    return null;
  }
}

function saveStoredSimCall(call: StoredSimCall | null) {
  if (typeof window === "undefined") return;
  try {
    if (call) {
      localStorage.setItem(ACTIVE_SIM_CALL_KEY, JSON.stringify(call));
    } else {
      localStorage.removeItem(ACTIVE_SIM_CALL_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export function DialerProvider({ children }: { children: React.ReactNode }) {
  const { user, refreshCounts } = useAuth();
  const [activeCall, setActiveCall] = useState<ActiveCallState | null>(null);
  const [pendingDisposition, setPendingDisposition] = useState<PendingDispositionState | null>(null);
  const [incomingPopup, setIncomingPopup] = useState<IncomingPopupState | null>(null);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [muted, setMuted] = useState(false);
  const [onHold, setOnHold] = useState(false);
  const [dialerError, setDialerError] = useState<string | null>(null);

  // Mandatory disposition form state
  const [dispositions, setDispositions] = useState<any[]>([]);
  const [dispCode, setDispCode] = useState("INTERESTED");
  const [dispNote, setDispNote] = useState("");
  const [dispFollowup, setDispFollowup] = useState("");
  const [dispCustomerName, setDispCustomerName] = useState("");
  const [submittingDisp, setSubmittingDisp] = useState(false);
  const [simAutoEnded, setSimAutoEnded] = useState(false);

  const timerRef = useRef<NodeJS.Timeout | null>(null);
  const callStartedAtRef = useRef<number | null>(null);
  const activeCallRef = useRef<ActiveCallState | null>(null);
  const simDialActiveRef = useRef<boolean>(false);
  const simBackgroundedAtRef = useRef<number | null>(null);
  const simEndingRef = useRef<boolean>(false);

  const refreshPending = useCallback(async () => {
    if (!getStoredToken()) return;
    try {
      const res = await apiFetch("/telephony/pending-disposition");
      setPendingDisposition(res.pending || null);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    if (!user) return;
    refreshPending();
    apiFetch("/settings/metadata")
      .then((m) => {
        setDispositions(m.dispositions || []);
        if (m.dispositions?.[0]?.code) setDispCode(m.dispositions[0].code);
      })
      .catch(() => {});
  }, [user, refreshPending]);

  // WebSocket listener for incoming call popup
  useEffect(() => {
    if (!user || !user.company_id) return;
    const token = getStoredToken();
    if (!token) return;
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const host = window.location.hostname === "localhost" ? "127.0.0.1:8000" : window.location.host;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(`${proto}//${host}/api/v1/ws?token=${encodeURIComponent(token)}`);
      ws.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data);
          if (data.type === "INCOMING_CALL_POPUP") {
            setIncomingPopup(data);
          } else if (data.type === "PRESENCE_UPDATE" && typeof window !== "undefined") {
            window.dispatchEvent(new CustomEvent("pulsedesk:presence", { detail: data }));
          }
        } catch {
          // ignore
        }
      };
    } catch {
      // ignore
    }
    return () => {
      ws?.close();
    };
  }, [user]);

  useEffect(() => {
    activeCallRef.current = activeCall;
    if (activeCall) {
      if (!callStartedAtRef.current) {
        callStartedAtRef.current = Date.now();
      }
      const syncWallClock = () => {
        if (callStartedAtRef.current) {
          setElapsedSec(Math.max(0, Math.floor((Date.now() - callStartedAtRef.current) / 1000)));
        }
      };
      syncWallClock();
      timerRef.current = setInterval(syncWallClock, 1000);
    } else {
      if (timerRef.current) clearInterval(timerRef.current);
      callStartedAtRef.current = null;
      setElapsedSec(0);
      setMuted(false);
      setOnHold(false);
    }
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, [activeCall]);

  const launchNativeSimDialer = useCallback((rawPhone?: string) => {
    if (typeof window === "undefined" || !rawPhone) return;
    const cleanPhone = rawPhone.replace(/[^\d+]/g, "");
    if (!cleanPhone) return;
    simDialActiveRef.current = true;
    simBackgroundedAtRef.current = null;
    simEndingRef.current = false;
    const link = document.createElement("a");
    link.href = `tel:${cleanPhone}`;
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }, []);

  const finalizeReturnedSimCall = useCallback(
    async (simCall: StoredSimCall) => {
      if (simEndingRef.current) return;
      simEndingRef.current = true;
      simDialActiveRef.current = false;
      simBackgroundedAtRef.current = null;
      saveStoredSimCall(null);

      const finalDur = Math.max(1, Math.floor((Date.now() - simCall.started_at) / 1000));
      setActiveCall(null);
      setSimAutoEnded(true);

      // Show Disposition modal immediately while syncing hangup with backend
      setPendingDisposition({
        call_id: simCall.call_id,
        lead_id: simCall.lead_id,
        lead_name: simCall.lead_name,
        phone: simCall.phone,
        status: "COMPLETED",
        calling_mode: "SIM",
        duration_sec: finalDur,
      });

      try {
        await apiFetch(`/telephony/calls/${simCall.call_id}/hangup?duration_sec=${finalDur}`, {
          method: "POST",
        });
      } catch {
        // Retry once if cellular data is still reconnecting after call end
        await new Promise((r) => setTimeout(r, 800));
        await apiFetch(`/telephony/calls/${simCall.call_id}/hangup?duration_sec=${finalDur}`, {
          method: "POST",
        }).catch(() => {});
      }
      await refreshPending();
      simEndingRef.current = false;
    },
    [refreshPending]
  );

  // Recover active SIM call if Android killed/reloaded the app while on the native Phone Dialer
  useEffect(() => {
    if (!user) return;
    const stored = readStoredSimCall();
    if (stored && Date.now() - stored.started_at >= 1200) {
      finalizeReturnedSimCall(stored);
    }
  }, [user, finalizeReturnedSimCall]);

  // Auto-stop SIM call timer when returning from native Phone Dialer (visibilitychange / focus)
  useEffect(() => {
    if (typeof window === "undefined") return;

    const markBackgrounded = () => {
      if (simDialActiveRef.current && (activeCallRef.current || readStoredSimCall())) {
        simBackgroundedAtRef.current = Date.now();
      }
    };

    const handleReturnFromDialer = async () => {
      const stored = readStoredSimCall();
      const current = activeCallRef.current;
      if (simEndingRef.current) return;

      if (stored && Date.now() - stored.started_at >= 1200) {
        const wasBackgrounded = simBackgroundedAtRef.current !== null || !current;
        if (wasBackgrounded) {
          await finalizeReturnedSimCall(stored);
          return;
        }
      }

      if (!simDialActiveRef.current || !current) return;
      const now = Date.now();
      const startedAt = callStartedAtRef.current || now;
      const sinceStartMs = now - startedAt;
      if (simBackgroundedAtRef.current === null || sinceStartMs < 1200) return;

      await finalizeReturnedSimCall({
        call_id: current.call_id,
        lead_id: current.lead_id,
        lead_name: current.lead_name,
        phone: current.phone,
        calling_mode: current.calling_mode,
        started_at: startedAt,
      });
    };

    const onVisibilityChange = () => {
      if (document.visibilityState === "hidden") {
        markBackgrounded();
      } else if (document.visibilityState === "visible") {
        handleReturnFromDialer();
      }
    };

    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("blur", markBackgrounded);
    window.addEventListener("focus", handleReturnFromDialer);
    window.addEventListener("pageshow", handleReturnFromDialer);

    return () => {
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("blur", markBackgrounded);
      window.removeEventListener("focus", handleReturnFromDialer);
      window.removeEventListener("pageshow", handleReturnFromDialer);
    };
  }, [finalizeReturnedSimCall]);

  const startCall = async (opts: {
    leadId?: string;
    phone?: string;
    name?: string;
    saveAsLead?: boolean;
    viaSim?: boolean;
  }) => {
    setDialerError(null);
    setSimAutoEnded(false);
    const useSim = opts.viaSim ?? user?.calling_mode === "SIM";
    try {
      const res = await apiFetch<ActiveCallState>("/telephony/calls/initiate", {
        method: "POST",
        body: JSON.stringify({
          lead_id: opts.leadId,
          phone: opts.phone,
          name: opts.name || undefined,
          save_as_lead: Boolean(opts.saveAsLead),
          calling_mode: useSim ? "SIM" : "VIRTUAL",
        }),
      });
      const startedAt = Date.now();
      callStartedAtRef.current = startedAt;
      setActiveCall(res);
      if (useSim) {
        saveStoredSimCall({
          call_id: res.call_id,
          lead_id: res.lead_id,
          lead_name: res.lead_name,
          phone: res.phone,
          calling_mode: "SIM",
          started_at: startedAt,
        });
        launchNativeSimDialer(res.dial_phone || res.phone);
      } else {
        simDialActiveRef.current = false;
        saveStoredSimCall(null);
      }
    } catch (err: any) {
      await refreshPending();
      setDialerError(err.message || "Could not initiate call");
    }
  };

  const endCall = async () => {
    if (!activeCall) return;
    const callId = activeCall.call_id;
    const wallDur = callStartedAtRef.current
      ? Math.max(1, Math.floor((Date.now() - callStartedAtRef.current) / 1000))
      : Math.max(1, elapsedSec);
    simDialActiveRef.current = false;
    simBackgroundedAtRef.current = null;
    saveStoredSimCall(null);
    setActiveCall(null);
    await apiFetch(`/telephony/calls/${callId}/hangup?duration_sec=${wallDur}`, {
      method: "POST",
    });
    await refreshPending();
  };

  const simulateEvent = async (event: "CONNECTED" | "COMPLETED" | "MISSED") => {
    if (!activeCall) return;
    const res = await apiFetch("/telephony/mock/simulate-event", {
      method: "POST",
      body: JSON.stringify({
        event,
        call_id: activeCall.call_id,
        duration_sec: event === "COMPLETED" ? Math.max(12, elapsedSec) : 0,
      }),
    });
    if (event === "CONNECTED") {
      setActiveCall((prev) => (prev ? { ...prev, status: "CONNECTED" } : null));
    } else {
      setActiveCall(null);
      await refreshPending();
    }
    return res;
  };

  const simulateInboundCall = async (phone = "9876543210", missed = false) => {
    const res = await apiFetch("/telephony/mock/simulate-event", {
      method: "POST",
      body: JSON.stringify({
        event: "INBOUND_CALL",
        from_phone: phone,
        duration_sec: missed ? 0 : 15,
      }),
    });
    setIncomingPopup({
      call_id: res.call_id,
      lead_id: res.lead_id,
      lead_name: res.lead_name,
      phone,
      status: res.lead_status,
      last_note: res.last_note || "No prior notes",
      call_status: missed ? "MISSED" : "RINGING",
    });
    refreshCounts();
  };

  const handleDispositionSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pendingDisposition) return;
    setSubmittingDisp(true);
    try {
      await apiFetch(`/telephony/calls/${pendingDisposition.call_id}/disposition`, {
        method: "POST",
        body: JSON.stringify({
          disposition_code: dispCode,
          note: dispNote || undefined,
          next_followup_at: dispFollowup ? new Date(dispFollowup).toISOString() : undefined,
          customer_name: dispCustomerName.trim() || undefined,
        }),
      });
      setPendingDisposition(null);
      setDispNote("");
      setDispFollowup("");
      setDispCustomerName("");
      setSimAutoEnded(false);
      setDialerError(null);
      refreshCounts();
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("pulsedesk:call-disposed"));
      }
    } finally {
      setSubmittingDisp(false);
    }
  };

  const formatTimer = (sec: number) => {
    const m = String(Math.floor(sec / 60)).padStart(2, "0");
    const s = String(sec % 60).padStart(2, "0");
    return `${m}:${s}`;
  };

  return (
    <DialerContext.Provider
      value={{
        activeCall,
        pendingDisposition,
        incomingPopup,
        elapsedSec,
        muted,
        onHold,
        toggleMute: () => setMuted((m) => !m),
        toggleHold: () => setOnHold((h) => !h),
        startCall,
        adoptActiveCall: (call: ActiveCallState, opts?: { launchSimDialer?: boolean }) => {
          const startedAt = Date.now();
          callStartedAtRef.current = startedAt;
          setSimAutoEnded(false);
          setActiveCall(call);
          if (opts?.launchSimDialer) {
            saveStoredSimCall({
              call_id: call.call_id,
              lead_id: call.lead_id,
              lead_name: call.lead_name,
              phone: call.phone,
              calling_mode: "SIM",
              started_at: startedAt,
            });
            launchNativeSimDialer(call.dial_phone || call.phone);
          } else {
            simDialActiveRef.current = false;
            saveStoredSimCall(null);
          }
        },
        endCall,
        simulateEvent,
        simulateInboundCall,
        dismissIncoming: () => setIncomingPopup(null),
        refreshPending,
        dialerError,
        clearDialerError: () => setDialerError(null),
      }}
    >
      {children}

      {/* Floating Active Call / Alert Overlay (positioned above mobile bottom nav bar) */}
      {user && (activeCall || incomingPopup || dialerError || pendingDisposition) && (
        <div className="fixed bottom-20 right-3 left-3 sm:left-auto lg:bottom-5 sm:right-5 z-40 flex flex-col items-end gap-3">
          {dialerError && (
            <div className="px-4 py-2.5 rounded-xl bg-red-600 text-white text-xs font-semibold shadow-lg flex items-center gap-2">
              <AlertCircle className="w-4 h-4" />
              <span>{dialerError}</span>
              <button onClick={() => setDialerError(null)}>
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {incomingPopup && (
            <div className="w-80 bg-white dark:bg-slate-900 rounded-2xl shadow-2xl border-2 border-[#2563EB] p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 text-xs font-bold text-[#2563EB]">
                  <PhoneIncoming className="w-4 h-4 animate-pulse" />
                  {incomingPopup.call_status === "MISSED" ? "Missed Call Alert" : "Incoming Virtual Call"}
                </span>
                <button onClick={() => setIncomingPopup(null)} className="text-slate-400 hover:text-slate-600">
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div>
                <div className="font-bold text-sm">{incomingPopup.lead_name}</div>
                <div className="text-xs text-slate-500">
                  {incomingPopup.phone} • Status: <b className="text-[#2563EB]">{incomingPopup.status}</b>
                </div>
                <div className="text-[11px] text-slate-500 mt-1 bg-slate-50 dark:bg-slate-800 p-2 rounded-lg">
                  Last Note: {incomingPopup.last_note}
                </div>
              </div>
              <div className="flex gap-2">
                <button
                  onClick={() => {
                    const p = incomingPopup.phone;
                    const lid = incomingPopup.lead_id || undefined;
                    setIncomingPopup(null);
                    startCall({ leadId: lid, phone: lid ? undefined : p });
                  }}
                  className="flex-1 py-1.5 rounded-xl bg-[#2563EB] text-white text-xs font-semibold"
                >
                  Call Back
                </button>
                <Link
                  href="/leads"
                  onClick={() => setIncomingPopup(null)}
                  className="px-3 py-1.5 rounded-xl border border-slate-300 text-xs font-semibold"
                >
                  Open Lead
                </Link>
              </div>
            </div>
          )}

          {activeCall ? (
            <div className="w-full sm:w-80 bg-[#0F172A] text-white rounded-2xl shadow-2xl p-4 space-y-3 border border-slate-700">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-blue-300">
                  <Radio className="w-3.5 h-3.5 text-emerald-400 animate-pulse" />
                  {activeCall.calling_mode === "SIM" ? "PHONE SIM" : activeCall.calling_mode} • {activeCall.status}
                </span>
                <span className="font-mono text-sm font-bold text-white">
                  {formatTimer(elapsedSec)}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-bold text-sm truncate">{activeCall.lead_name}</div>
                  <div className="text-xs text-slate-300">{activeCall.phone}</div>
                </div>
                {activeCall.calling_mode === "SIM" && (
                  <button
                    type="button"
                    onClick={() => launchNativeSimDialer(activeCall.dial_phone || activeCall.phone)}
                    className="px-2.5 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-semibold inline-flex items-center gap-1 shrink-0"
                  >
                    <Smartphone className="w-3.5 h-3.5" /> Redial SIM
                  </button>
                )}
              </div>
              <div className="flex items-center justify-between gap-2">
                <button
                  onClick={() => setMuted(!muted)}
                  className={`flex-1 py-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1 ${
                    muted ? "bg-amber-500 text-slate-950" : "bg-slate-800 hover:bg-slate-700"
                  }`}
                >
                  {muted ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
                  {muted ? "Muted" : "Mute"}
                </button>
                <button
                  onClick={() => setOnHold(!onHold)}
                  className={`flex-1 py-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1 ${
                    onHold ? "bg-amber-500 text-slate-950" : "bg-slate-800 hover:bg-slate-700"
                  }`}
                >
                  {onHold ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
                  {onHold ? "Resume" : "Hold"}
                </button>
                <button
                  onClick={endCall}
                  className="flex-1 py-2 rounded-xl bg-red-600 hover:bg-red-700 text-white text-xs font-semibold flex items-center justify-center gap-1"
                >
                  <PhoneOff className="w-3.5 h-3.5" /> End
                </button>
              </div>
            </div>
          ) : pendingDisposition ? (
            <Link
              href="/dialer"
              className="px-4 py-3 rounded-full bg-amber-600 hover:bg-amber-700 text-white shadow-xl flex items-center gap-2 text-xs font-semibold transition"
            >
              <PhoneCall className="w-4 h-4" />
              <span>Disposition Required!</span>
            </Link>
          ) : null}
        </div>
      )}

      {/* Mandatory Post-Call Disposition Lock Modal */}
      {user && pendingDisposition && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 backdrop-blur-sm p-4">
          <form
            onSubmit={handleDispositionSubmit}
            className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 space-y-4"
          >
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-blue-50 dark:bg-blue-950 text-[#2563EB] flex items-center justify-center shrink-0">
                <Phone className="w-5 h-5" />
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[11px] font-bold uppercase text-amber-600">
                    Mandatory Post-Call Disposition
                  </span>
                  {(simAutoEnded || pendingDisposition.calling_mode === "SIM") && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 text-[10px] font-bold">
                      <CheckCircle2 className="w-3 h-3" /> Call Ended
                    </span>
                  )}
                </div>
                <h3 className="font-bold text-base truncate">
                  {pendingDisposition.lead_name} ({pendingDisposition.phone})
                </h3>
                <p className="text-xs text-slate-500">
                  {pendingDisposition.calling_mode} • Duration: {pendingDisposition.duration_sec}s — Submit to unlock next call
                </p>
              </div>
            </div>

            {(!pendingDisposition.lead_id ||
              pendingDisposition.lead_name === "Manual Number" ||
              pendingDisposition.lead_name === "Unknown") && (
              <div>
                <label
                  htmlFor="ucm-customer-name"
                  className="block text-xs font-semibold mb-1 inline-flex items-center gap-1"
                >
                  <UserPlus className="w-3.5 h-3.5 text-[#2563EB]" />
                  Customer Name (Save to Lead Profile)
                </label>
                <input
                  id="ucm-customer-name"
                  type="text"
                  value={dispCustomerName}
                  onChange={(e) => setDispCustomerName(e.target.value)}
                  placeholder="Enter customer's real name..."
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
                />
              </div>
            )}

            <div>
              <label className="block text-xs font-semibold mb-1">Call Outcome *</label>
              <select
                value={dispCode}
                onChange={(e) => setDispCode(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
              >
                {dispositions.map((d) => (
                  <option key={d.id} value={d.code}>
                    {d.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold mb-1">Call Notes</label>
              <textarea
                rows={3}
                value={dispNote}
                onChange={(e) => setDispNote(e.target.value)}
                placeholder="Summarize what the lead said..."
                className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold mb-1">
                Next Follow-up Date & Time (optional)
              </label>
              <input
                type="datetime-local"
                value={dispFollowup}
                onChange={(e) => setDispFollowup(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
              />
            </div>

            <button
              type="submit"
              disabled={submittingDisp}
              className="w-full py-2.5 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-sm font-semibold"
            >
              {submittingDisp ? "Saving..." : "Submit Disposition & Unlock Dialer"}
            </button>
          </form>
        </div>
      )}
    </DialerContext.Provider>
  );
}

export function useDialer() {
  const ctx = useContext(DialerContext);
  if (!ctx) throw new Error("useDialer must be used inside DialerProvider");
  return ctx;
}
