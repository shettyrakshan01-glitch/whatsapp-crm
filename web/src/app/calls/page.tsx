"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BrainCircuit, PhoneIncoming, PhoneOutgoing, Plus, Volume2, X } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { API_BASE, apiFetch, getStoredToken } from "@/lib/api";

function RecordingPlayer({ callId }: { callId: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const loadAudio = async () => {
    setLoading(true);
    try {
      const token = getStoredToken();
      const res = await fetch(`${API_BASE}/calls/${callId}/recording`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) return;
      const blob = await res.blob();
      setSrc(URL.createObjectURL(blob));
    } finally {
      setLoading(false);
    }
  };

  if (src) {
    return <audio controls autoPlay src={src} className="h-8 w-44" />;
  }

  return (
    <button
      onClick={loadAudio}
      disabled={loading}
      className="px-2.5 py-1 rounded-lg bg-blue-50 hover:bg-blue-100 text-[#2563EB] text-xs font-semibold inline-flex items-center gap-1"
    >
      <Volume2 className="w-3.5 h-3.5" /> {loading ? "Loading..." : "Play"}
    </button>
  );
}

export default function CallHistoryPage() {
  const { user, refreshCounts } = useAuth();
  const isAdminOrMgr = user?.role === "ADMIN" || user?.role === "MANAGER";
  const [calls, setCalls] = useState<any[]>([]);
  const [qaEnabled, setQaEnabled] = useState(false);
  const [employees, setEmployees] = useState<any[]>([]);
  const [dispositions, setDispositions] = useState<any[]>([]);
  const [modeFilter, setModeFilter] = useState("");
  const [directionFilter, setDirectionFilter] = useState("");
  const [agentFilter, setAgentFilter] = useState("");
  const [qaModalData, setQaModalData] = useState<any>(null);
  const [qaLoading, setQaLoading] = useState(false);

  // Add Manual Call / Number modal
  const [manualOpen, setManualOpen] = useState(false);
  const [manualForm, setManualForm] = useState({
    name: "",
    phone: "",
    direction: "OUTBOUND",
    calling_mode: "MANUAL_LOG",
    duration_sec: 60,
    disposition_code: "INTERESTED",
    note: "",
    save_as_lead: true,
  });
  const [manualErr, setManualErr] = useState<string | null>(null);
  const [savingManual, setSavingManual] = useState(false);

  const load = useCallback(async () => {
    const params = new URLSearchParams();
    if (modeFilter) params.set("mode", modeFilter);
    if (directionFilter) params.set("direction", directionFilter);
    if (agentFilter) params.set("agent_id", agentFilter);
    const res = await apiFetch(`/calls?${params.toString()}`);
    setCalls(res.items || []);
    setQaEnabled(Boolean(res.qa_module_enabled));
  }, [modeFilter, directionFilter, agentFilter]);

  useEffect(() => {
    if (!user) return;
    load();
    apiFetch("/settings/metadata")
      .then((m) => setDispositions(m.dispositions || []))
      .catch(() => {});
    if (isAdminOrMgr) {
      apiFetch("/employees").then(setEmployees).catch(() => {});
    }
  }, [user, load, isAdminOrMgr]);

  const openQaInspector = async (callId: string) => {
    setQaLoading(true);
    try {
      const qa = await apiFetch(`/calls/${callId}/qa/analyze`, { method: "POST" });
      setQaModalData(qa);
      load();
    } finally {
      setQaLoading(false);
    }
  };

  const handleSaveManualCall = async (e: React.FormEvent) => {
    e.preventDefault();
    setManualErr(null);
    setSavingManual(true);
    try {
      await apiFetch("/calls/manual", {
        method: "POST",
        body: JSON.stringify(manualForm),
      });
      setManualOpen(false);
      setManualForm({
        name: "",
        phone: "",
        direction: "OUTBOUND",
        calling_mode: "MANUAL_LOG",
        duration_sec: 60,
        disposition_code: dispositions[0]?.code || "INTERESTED",
        note: "",
        save_as_lead: true,
      });
      await Promise.all([load(), refreshCounts()]);
    } catch (err: any) {
      setManualErr(err.message || "Failed to add manual entry");
    } finally {
      setSavingManual(false);
    }
  };

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold">Call History, Recordings & AI QA</h2>
            <p className="text-xs text-slate-500">
              Unified Virtual Number, SIM & Manual call logs, playback, and AI Call Quality scoring
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={modeFilter}
              onChange={(e) => setModeFilter(e.target.value)}
              className="px-3 py-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium"
            >
              <option value="">All Modes</option>
              <option value="VIRTUAL">Virtual Mode</option>
              <option value="SIM">SIM Mode</option>
              <option value="MANUAL_LOG">Manual Log</option>
            </select>

            <select
              value={directionFilter}
              onChange={(e) => setDirectionFilter(e.target.value)}
              className="px-3 py-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium"
            >
              <option value="">All Directions</option>
              <option value="OUTBOUND">Outbound</option>
              <option value="INBOUND">Inbound</option>
            </select>

            {isAdminOrMgr && (
              <select
                value={agentFilter}
                onChange={(e) => setAgentFilter(e.target.value)}
                className="px-3 py-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium"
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
              onClick={() => {
                setManualErr(null);
                setManualOpen(true);
              }}
              className="px-3.5 py-1.5 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold flex items-center gap-1.5 shadow-sm"
            >
              <Plus className="w-3.5 h-3.5" /> Add Manual Number / Call
            </button>
          </div>
        </div>

        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 dark:bg-slate-950 text-xs text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-3 text-left">Lead / Contact</th>
                <th className="px-4 py-3 text-left">Agent</th>
                <th className="px-4 py-3 text-left">Mode</th>
                <th className="px-4 py-3 text-left">Direction & Status</th>
                <th className="px-4 py-3 text-left">Duration</th>
                <th className="px-4 py-3 text-left">QA & Sentiment</th>
                <th className="px-4 py-3 text-right">Recording</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {calls.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/30">
                  <td className="px-4 py-3">
                    <div className="font-semibold">{c.lead_name}</div>
                    <div className="text-xs text-slate-400">
                      {c.phone} • {new Date(c.started_at).toLocaleString()}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-xs">{c.agent_name}</td>
                  <td className="px-4 py-3">
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                        c.calling_mode === "SIM"
                          ? "bg-amber-100 text-amber-800"
                          : c.calling_mode === "MANUAL_LOG"
                          ? "bg-slate-200 text-slate-700"
                          : "bg-blue-100 text-blue-700"
                      }`}
                    >
                      {c.calling_mode}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-xs">
                    <div className="inline-flex items-center gap-1 font-medium">
                      {c.direction === "INBOUND" ? (
                        <PhoneIncoming className="w-3.5 h-3.5 text-blue-600" />
                      ) : (
                        <PhoneOutgoing className="w-3.5 h-3.5 text-slate-500" />
                      )}
                      {c.direction} • {c.status}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-xs font-mono">{c.duration_sec}s</td>
                  <td className="px-4 py-3 text-xs">
                    {qaEnabled ? (
                      <button
                        onClick={() => openQaInspector(c.id)}
                        disabled={qaLoading}
                        className="px-2.5 py-1 rounded-lg bg-blue-50 hover:bg-blue-100 text-[#2563EB] font-semibold inline-flex items-center gap-1"
                      >
                        <BrainCircuit className="w-3.5 h-3.5" />
                        {c.qa_score ? `${c.qa_score}/100 (${c.qa_sentiment})` : "Analyze QA"}
                      </button>
                    ) : (
                      <span className="text-[11px] text-slate-400">Enterprise Plan</span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {c.has_recording ? (
                      <RecordingPlayer callId={c.id} />
                    ) : (
                      <span className="text-xs text-slate-400">No recording</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Add Manual Number / Call Modal */}
      {manualOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <form
            onSubmit={handleSaveManualCall}
            className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-3.5 shadow-2xl border border-slate-200 dark:border-slate-800"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-base">Add Manual Number & Call Log</h3>
              <button type="button" onClick={() => setManualOpen(false)}>
                <X className="w-4 h-4" />
              </button>
            </div>

            {manualErr && (
              <div className="p-2.5 rounded-xl bg-red-50 text-red-700 text-xs font-semibold">
                {manualErr}
              </div>
            )}

            <div>
              <label className="block text-xs font-semibold mb-1">Contact Name *</label>
              <input
                required
                placeholder="e.g. Suresh Kumar"
                value={manualForm.name}
                onChange={(e) => setManualForm({ ...manualForm, name: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold mb-1">Phone Number *</label>
              <input
                required
                placeholder="e.g. 9876501234 or +919876501234"
                value={manualForm.phone}
                onChange={(e) => setManualForm({ ...manualForm, phone: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
              />
            </div>

            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="block text-[11px] font-semibold mb-1">Direction</label>
                <select
                  value={manualForm.direction}
                  onChange={(e) => setManualForm({ ...manualForm, direction: e.target.value })}
                  className="w-full px-2.5 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
                >
                  <option value="OUTBOUND">Outbound</option>
                  <option value="INBOUND">Inbound</option>
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-semibold mb-1">Mode</label>
                <select
                  value={manualForm.calling_mode}
                  onChange={(e) => setManualForm({ ...manualForm, calling_mode: e.target.value })}
                  className="w-full px-2.5 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
                >
                  <option value="MANUAL_LOG">Manual</option>
                  <option value="VIRTUAL">Virtual</option>
                  <option value="SIM">SIM</option>
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-semibold mb-1">Duration (sec)</label>
                <input
                  type="number"
                  min={0}
                  value={manualForm.duration_sec}
                  onChange={(e) =>
                    setManualForm({ ...manualForm, duration_sec: Number(e.target.value || 0) })
                  }
                  className="w-full px-2.5 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold mb-1">Disposition</label>
              <select
                value={manualForm.disposition_code}
                onChange={(e) => setManualForm({ ...manualForm, disposition_code: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
              >
                <option value="">None</option>
                {dispositions.map((d) => (
                  <option key={d.id} value={d.code}>
                    {d.label}
                  </option>
                ))}
              </select>
            </div>

            <textarea
              rows={2}
              placeholder="Call notes..."
              value={manualForm.note}
              onChange={(e) => setManualForm({ ...manualForm, note: e.target.value })}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
            />

            <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={manualForm.save_as_lead}
                onChange={(e) => setManualForm({ ...manualForm, save_as_lead: e.target.checked })}
              />
              Save this contact to CRM Leads
            </label>

            <button
              type="submit"
              disabled={savingManual}
              className="w-full py-2.5 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-sm font-semibold"
            >
              {savingManual ? "Saving..." : "Save Manual Entry"}
            </button>
          </form>
        </div>
      )}

      {/* Call QA & Transcript Modal */}
      {qaModalData && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <div className="w-full max-w-2xl bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-4 shadow-2xl border border-slate-200 dark:border-slate-800 max-h-[85vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <BrainCircuit className="w-5 h-5 text-[#2563EB]" />
                <h3 className="font-bold text-base">AI Call Quality & Sentiment Analysis</h3>
              </div>
              <button onClick={() => setQaModalData(null)}><X className="w-4 h-4" /></button>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <div className="px-4 py-2 rounded-xl bg-blue-50 text-[#2563EB] font-bold text-lg">
                Score: {qaModalData.overall_score}/100
              </div>
              <span
                className={`px-3 py-1 rounded-full text-xs font-bold ${
                  qaModalData.sentiment === "POSITIVE"
                    ? "bg-emerald-100 text-emerald-700"
                    : qaModalData.sentiment === "NEGATIVE"
                    ? "bg-red-100 text-red-700"
                    : "bg-slate-200 text-slate-700"
                }`}
              >
                Sentiment: {qaModalData.sentiment}
              </span>
              {(qaModalData.keyword_alerts || []).map((a: any, idx: number) => (
                <span
                  key={idx}
                  className={`px-2.5 py-1 rounded-full text-[11px] font-semibold ${
                    a.severity === "warning"
                      ? "bg-red-100 text-red-700"
                      : "bg-blue-100 text-blue-700"
                  }`}
                >
                  #{a.keyword}
                </span>
              ))}
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              {Object.entries(qaModalData.scores_breakdown || {}).map(([k, v]) => (
                <div key={k} className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/50">
                  <div className="text-[11px] text-slate-500 capitalize">{k.replace("_", " ")}</div>
                  <div className="text-lg font-bold text-[#2563EB]">{String(v)}%</div>
                </div>
              ))}
            </div>

            <div className="p-3.5 rounded-xl bg-[#EFF6FF] dark:bg-blue-950/30 border border-blue-200 text-xs">
              <div className="font-bold text-[#2563EB] uppercase text-[10px] mb-1">Auto Summary</div>
              <p>{qaModalData.ai_summary}</p>
            </div>

            <div className="space-y-2">
              <div className="text-xs font-bold uppercase text-slate-400">Transcript</div>
              <div className="space-y-2">
                {(qaModalData.transcript || []).map((t: any, i: number) => (
                  <div key={i} className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/40 text-xs">
                    <span className="font-bold text-[#2563EB]">{t.speaker}</span>{" "}
                    <span className="text-slate-400">[{t.time}]</span>: {t.text}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
