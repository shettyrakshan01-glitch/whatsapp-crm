"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { apiFetch } from "@/lib/api";

export default function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const [meta, setMeta] = useState<any>(null);
  const [telCfg, setTelCfg] = useState<any>(null);
  const [waCfg, setWaCfg] = useState<any>({
    provider_mode: "MOCK",
    phone_number_id: "",
    waba_id: "",
    access_token: "",
    webhook_verify_token: "pulsedesk-verify-token",
  });
  const [waTestResult, setWaTestResult] = useState<string | null>(null);
  const [loginHist, setLoginHist] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [newStatus, setNewStatus] = useState("");
  const [newFieldLabel, setNewFieldLabel] = useState("");
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const load = async () => {
    const [m, tc, wc, lh, al] = await Promise.all([
      apiFetch("/settings/metadata"),
      apiFetch("/telephony/settings"),
      apiFetch("/whatsapp/settings").catch(() => null),
      apiFetch("/auth/login-history").catch(() => []),
      apiFetch("/auth/audit-logs").catch(() => []),
    ]);
    setMeta(m);
    setTelCfg(tc);
    if (wc) setWaCfg((prev: any) => ({ ...prev, ...wc, access_token: "" }));
    setLoginHist(lh);
    setAuditLogs(al);
  };

  useEffect(() => {
    if (user) load();
  }, [user]);

  const notifySaved = (msg: string) => {
    setSavedMsg(msg);
    setTimeout(() => setSavedMsg(null), 2500);
  };

  const updateTelephony = async (patch: Record<string, any>) => {
    await apiFetch("/telephony/settings", {
      method: "PATCH",
      body: JSON.stringify(patch),
    });
    await Promise.all([load(), refreshUser()]);
    notifySaved("Dialer & Telephony settings updated");
  };

  const saveWhatsApp = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch("/whatsapp/settings", {
      method: "PUT",
      body: JSON.stringify(waCfg),
    });
    await load();
    notifySaved("WhatsApp Cloud API settings saved");
  };

  const testWhatsApp = async () => {
    const res = await apiFetch("/whatsapp/settings/test-connection", { method: "POST" });
    setWaTestResult(
      res.connected
        ? `Connected (${res.mode}) — ${res.display_phone || "Verified"}`
        : `Failed: ${res.error}`
    );
  };

  const addStatus = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newStatus.trim()) return;
    await apiFetch("/settings/statuses", {
      method: "POST",
      body: JSON.stringify({ name: newStatus, color_badge: "blue" }),
    });
    setNewStatus("");
    load();
  };

  const addCustomField = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newFieldLabel.trim()) return;
    await apiFetch("/settings/custom-fields", {
      method: "POST",
      body: JSON.stringify({
        field_key: newFieldLabel.toLowerCase().replace(/\s+/g, "_"),
        label: newFieldLabel,
        field_type: "TEXT",
      }),
    });
    setNewFieldLabel("");
    load();
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-xl font-bold">API Settings, Dialer & Audit Logs</h2>
            <p className="text-xs text-slate-500">
              Configure WhatsApp Cloud API, calling mode, telephony provider, statuses, and audit trails
            </p>
          </div>
          {savedMsg && (
            <span className="px-3 py-1.5 rounded-xl bg-emerald-50 text-emerald-700 text-xs font-semibold">
              {savedMsg}
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* WhatsApp Cloud API Settings */}
          <form
            onSubmit={saveWhatsApp}
            className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200 dark:border-slate-800 space-y-3"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-sm">WhatsApp Business Cloud API</h3>
              <span
                className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                  waCfg.connection_status === "CONNECTED"
                    ? "bg-emerald-100 text-emerald-700"
                    : "bg-amber-100 text-amber-700"
                }`}
              >
                {waCfg.connection_status || "MOCK"}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-2">
              {["MOCK", "META"].map((m) => (
                <button
                  type="button"
                  key={m}
                  onClick={() => setWaCfg({ ...waCfg, provider_mode: m })}
                  className={`py-2 rounded-xl text-xs font-semibold border ${
                    waCfg.provider_mode === m
                      ? "bg-[#2563EB] text-white border-[#2563EB]"
                      : "border-slate-300"
                  }`}
                >
                  {m === "MOCK" ? "Mock Sandbox" : "Meta Cloud API"}
                </button>
              ))}
            </div>

            <div className="grid grid-cols-2 gap-2">
              <input
                value={waCfg.phone_number_id || ""}
                onChange={(e) => setWaCfg({ ...waCfg, phone_number_id: e.target.value })}
                placeholder="Phone Number ID"
                className="px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
              />
              <input
                value={waCfg.waba_id || ""}
                onChange={(e) => setWaCfg({ ...waCfg, waba_id: e.target.value })}
                placeholder="WABA ID"
                className="px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
              />
            </div>

            <input
              value={waCfg.access_token || ""}
              onChange={(e) => setWaCfg({ ...waCfg, access_token: e.target.value })}
              placeholder="Meta Permanent Access Token (leave blank to keep existing)"
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
            />
            <input
              value={waCfg.webhook_verify_token || ""}
              onChange={(e) => setWaCfg({ ...waCfg, webhook_verify_token: e.target.value })}
              placeholder="Webhook Verify Token"
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
            />

            {waTestResult && (
              <div className="p-2.5 rounded-xl bg-blue-50 text-[#2563EB] text-xs font-semibold">
                {waTestResult}
              </div>
            )}

            <div className="flex gap-2">
              <button className="flex-1 py-2 rounded-xl bg-[#2563EB] text-white text-xs font-semibold">
                Save WA Settings
              </button>
              <button
                type="button"
                onClick={testWhatsApp}
                className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold"
              >
                Test Connection
              </button>
            </div>
          </form>

          {/* Dialer & Telephony Provider Settings */}
          <div className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200 dark:border-slate-800 space-y-3">
            <h3 className="font-semibold text-sm">Dialer & Telephony Provider</h3>
            <div className="grid grid-cols-2 gap-2">
              {["VIRTUAL", "SIM"].map((m) => (
                <button
                  key={m}
                  onClick={() => updateTelephony({ calling_mode: m })}
                  className={`py-2 rounded-xl text-xs font-semibold border ${
                    telCfg?.calling_mode === m
                      ? "bg-[#2563EB] text-white border-[#2563EB]"
                      : "border-slate-300"
                  }`}
                >
                  {m} Mode
                </button>
              ))}
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-slate-500 mb-1">
                Telephony Provider
              </label>
              <select
                value={telCfg?.provider || "MOCK"}
                onChange={(e) => updateTelephony({ provider: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
              >
                <option value="MOCK">MOCK (Built-in Dev Sandbox)</option>
                <option value="EXOTEL">Exotel</option>
                <option value="MYOPERATOR">MyOperator</option>
                <option value="KNOWLARITY">Knowlarity</option>
                <option value="OZONETEL">Ozonetel</option>
              </select>
            </div>

            <div className="flex items-center justify-between text-xs pt-1">
              <span>Allow Manual Dialing</span>
              <button
                onClick={() =>
                  updateTelephony({ manual_dialing_enabled: !telCfg?.manual_dialing_enabled })
                }
                className={`px-3 py-1 rounded-lg font-semibold ${
                  telCfg?.manual_dialing_enabled
                    ? "bg-emerald-100 text-emerald-700"
                    : "bg-red-100 text-red-700"
                }`}
              >
                {telCfg?.manual_dialing_enabled ? "Enabled" : "Disabled"}
              </button>
            </div>

            <div className="text-xs text-slate-500 pt-1">
              Virtual Number: <b>{telCfg?.virtual_number}</b> • Retention:{" "}
              <b>{meta?.company?.recording_retention_days} days</b>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200 dark:border-slate-800 space-y-3">
            <h3 className="font-semibold text-sm">Custom Lead Statuses</h3>
            <div className="flex flex-wrap gap-1.5">
              {(meta?.statuses || []).map((s: any) => (
                <span key={s.id} className="px-2.5 py-1 rounded-full bg-blue-50 text-[#2563EB] text-xs font-semibold">
                  {s.name}
                </span>
              ))}
            </div>
            <form onSubmit={addStatus} className="flex gap-2 pt-2">
              <input
                value={newStatus}
                onChange={(e) => setNewStatus(e.target.value)}
                placeholder="New status name..."
                className="flex-1 px-3 py-1.5 rounded-xl border border-slate-300 text-xs"
              />
              <button className="px-3 py-1.5 rounded-xl bg-[#2563EB] text-white text-xs font-semibold">
                Add
              </button>
            </form>
          </div>

          <div className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200 dark:border-slate-800 space-y-3">
            <h3 className="font-semibold text-sm">Custom Lead Fields</h3>
            <div className="flex flex-wrap gap-1.5">
              {(meta?.custom_fields || []).map((f: any) => (
                <span key={f.id} className="px-2.5 py-1 rounded-full bg-slate-100 text-slate-700 text-xs font-medium">
                  {f.label} ({f.field_type})
                </span>
              ))}
            </div>
            <form onSubmit={addCustomField} className="flex gap-2 pt-2">
              <input
                value={newFieldLabel}
                onChange={(e) => setNewFieldLabel(e.target.value)}
                placeholder="New custom field..."
                className="flex-1 px-3 py-1.5 rounded-xl border border-slate-300 text-xs"
              />
              <button className="px-3 py-1.5 rounded-xl bg-[#2563EB] text-white text-xs font-semibold">
                Add
              </button>
            </form>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200 dark:border-slate-800 space-y-3">
            <h3 className="font-semibold text-sm">Recent Login History</h3>
            <div className="max-h-56 overflow-y-auto divide-y divide-slate-100 text-xs">
              {loginHist.map((l) => (
                <div key={l.id} className="py-2 flex justify-between">
                  <div>
                    <span className="font-semibold">{l.email}</span> ({l.portal})
                    <div className="text-slate-400">{new Date(l.created_at).toLocaleString()}</div>
                  </div>
                  <span
                    className={`px-2 py-0.5 h-fit rounded-full font-semibold ${
                      l.status === "SUCCESS" ? "bg-emerald-100 text-emerald-700" : "bg-red-100 text-red-700"
                    }`}
                  >
                    {l.status}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200 dark:border-slate-800 space-y-3">
            <h3 className="font-semibold text-sm">Audit Logs</h3>
            <div className="max-h-56 overflow-y-auto divide-y divide-slate-100 text-xs">
              {auditLogs.map((a) => (
                <div key={a.id} className="py-2 flex justify-between">
                  <div>
                    <span className="font-semibold text-[#2563EB]">{a.action}</span> — {a.entity_type}
                    <div className="text-slate-400">{new Date(a.created_at).toLocaleString()}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
