"use client";

import React, { useEffect, useState } from "react";
import { Download, Megaphone, Plus, Power, X } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { apiFetch, downloadWithAuth } from "@/lib/api";

export default function CampaignsPage() {
  const { user } = useAuth();
  const [tab, setTab] = useState<"campaigns" | "auto">("campaigns");
  const [campaigns, setCampaigns] = useState<any[]>([]);
  const [rules, setRules] = useState<any[]>([]);
  const [templates, setTemplates] = useState<any[]>([]);

  const [newOpen, setNewOpen] = useState(false);
  const [campName, setCampName] = useState("");
  const [tplId, setTplId] = useState("");
  const [statusSlug, setStatusSlug] = useState("all");
  const [excelFile, setExcelFile] = useState<File | null>(null);

  const [ruleOpen, setRuleOpen] = useState(false);
  const [ruleForm, setRuleForm] = useState({
    name: "",
    trigger_type: "KEYWORD",
    keywords: "fee,donate",
    reply_text: "",
  });

  const load = async () => {
    const [cRes, rRes, tRes] = await Promise.all([
      apiFetch("/whatsapp/campaigns").catch(() => ({ items: [] })),
      apiFetch("/whatsapp/auto-responders").catch(() => ({ items: [] })),
      apiFetch("/whatsapp/templates?only_approved=true").catch(() => ({ items: [] })),
    ]);
    setCampaigns(cRes.items || []);
    setRules(rRes.items || []);
    const tpls = tRes.items || [];
    setTemplates(tpls);
    if (!tplId && tpls[0]) setTplId(tpls[0].id);
  };

  useEffect(() => {
    if (user) load();
  }, [user]);

  const handleLaunchCampaign = async (e: React.FormEvent) => {
    e.preventDefault();
    const fd = new FormData();
    fd.append("name", campName);
    fd.append("template_id", tplId);
    fd.append("status_slug", statusSlug);
    if (excelFile) fd.append("file", excelFile);
    await apiFetch("/whatsapp/campaigns", { method: "POST", body: fd });
    setNewOpen(false);
    setCampName("");
    setExcelFile(null);
    load();
  };

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch("/whatsapp/auto-responders", {
      method: "POST",
      body: JSON.stringify({
        name: ruleForm.name,
        trigger_type: ruleForm.trigger_type,
        keywords: ruleForm.keywords.split(",").map((k) => k.trim()).filter(Boolean),
        reply_text: ruleForm.reply_text,
      }),
    });
    setRuleOpen(false);
    load();
  };

  const toggleRule = async (id: string) => {
    await apiFetch(`/whatsapp/auto-responders/${id}/toggle`, { method: "PATCH" });
    load();
  };

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold">WhatsApp Broadcasts & Auto-Responders</h2>
            <p className="text-xs text-slate-500">
              Send bulk approved templates to CRM lists or uploaded Excel/CSV files
            </p>
          </div>
          <div className="flex gap-2">
            {tab === "campaigns" ? (
              <button
                onClick={() => setNewOpen(true)}
                className="px-4 py-2 rounded-xl bg-[#2563EB] text-white text-xs font-semibold flex items-center gap-1.5"
              >
                <Megaphone className="w-4 h-4" /> New Broadcast
              </button>
            ) : (
              <button
                onClick={() => setRuleOpen(true)}
                className="px-4 py-2 rounded-xl bg-[#2563EB] text-white text-xs font-semibold flex items-center gap-1.5"
              >
                <Plus className="w-4 h-4" /> Add Auto-Responder
              </button>
            )}
          </div>
        </div>

        <div className="flex gap-2">
          <button
            onClick={() => setTab("campaigns")}
            className={`px-4 py-2 rounded-xl text-xs font-semibold ${
              tab === "campaigns"
                ? "bg-[#2563EB] text-white"
                : "bg-white dark:bg-slate-900 border border-slate-200"
            }`}
          >
            Broadcast Campaigns
          </button>
          <button
            onClick={() => setTab("auto")}
            className={`px-4 py-2 rounded-xl text-xs font-semibold ${
              tab === "auto"
                ? "bg-[#2563EB] text-white"
                : "bg-white dark:bg-slate-900 border border-slate-200"
            }`}
          >
            Auto-Responders
          </button>
        </div>

        {tab === "campaigns" ? (
          <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm overflow-hidden">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 dark:bg-slate-950 text-xs text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-3 text-left">Campaign</th>
                  <th className="px-4 py-3 text-left">Template</th>
                  <th className="px-4 py-3 text-left">Recipients</th>
                  <th className="px-4 py-3 text-left">Sent / Delivered / Failed</th>
                  <th className="px-4 py-3 text-right">Failed Export</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {campaigns.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="p-8 text-center text-xs text-slate-500">
                      No broadcast campaigns yet.
                    </td>
                  </tr>
                ) : (
                  campaigns.map((c) => (
                    <tr key={c.id}>
                      <td className="px-4 py-3 font-semibold">{c.name}</td>
                      <td className="px-4 py-3 text-xs">{c.template_name}</td>
                      <td className="px-4 py-3 text-xs font-bold">{c.total_recipients}</td>
                      <td className="px-4 py-3 text-xs">
                        Sent: <b>{c.sent_count}</b> • Delivered: <b className="text-emerald-600">{c.delivered_count}</b> • Failed: <b className="text-red-600">{c.failed_count}</b>
                      </td>
                      <td className="px-4 py-3 text-right">
                        {c.failed_count > 0 && (
                          <button
                            onClick={() => downloadWithAuth(`/whatsapp/campaigns/${c.id}/failed-export`, `${c.name}_failed.csv`)}
                            className="px-3 py-1 rounded-lg border border-red-200 text-red-600 text-xs font-semibold inline-flex items-center gap-1"
                          >
                            <Download className="w-3 h-3" /> Failed CSV
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {rules.map((r) => (
              <div
                key={r.id}
                className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200 dark:border-slate-800 space-y-2.5"
              >
                <div className="flex items-center justify-between">
                  <div>
                    <div className="font-bold text-sm">{r.name}</div>
                    <div className="text-[11px] font-semibold text-[#2563EB]">{r.trigger_type}</div>
                  </div>
                  <button
                    onClick={() => toggleRule(r.id)}
                    className={`px-3 py-1 rounded-full text-xs font-semibold inline-flex items-center gap-1 ${
                      r.is_active ? "bg-emerald-100 text-emerald-700" : "bg-slate-100 text-slate-500"
                    }`}
                  >
                    <Power className="w-3 h-3" /> {r.is_active ? "Active" : "Paused"}
                  </button>
                </div>
                {r.keywords?.length > 0 && (
                  <div className="text-xs text-slate-500">
                    Keywords: <b>{r.keywords.join(", ")}</b>
                  </div>
                )}
                <p className="text-xs bg-slate-50 dark:bg-slate-800/50 p-3 rounded-xl">{r.reply_text}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      {newOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <form
            onSubmit={handleLaunchCampaign}
            className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-3 shadow-xl"
          >
            <div className="flex justify-between items-center">
              <h3 className="font-bold">Launch WhatsApp Broadcast</h3>
              <button type="button" onClick={() => setNewOpen(false)}><X className="w-4 h-4" /></button>
            </div>
            <input required placeholder="Campaign Name" value={campName} onChange={(e) => setCampName(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm" />
            <select value={tplId} onChange={(e) => setTplId(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm">
              {templates.map((t) => (
                <option key={t.id} value={t.id}>{t.name}</option>
              ))}
            </select>
            <select value={statusSlug} onChange={(e) => setStatusSlug(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm">
              <option value="all">All CRM Leads</option>
              <option value="new">New Leads Only</option>
              <option value="interested">Interested Leads</option>
              <option value="follow-up">Follow-up Leads</option>
            </select>
            <div className="text-xs text-slate-500">
              Or upload Excel/CSV recipient list (optional):
              <input type="file" accept=".xlsx,.csv" onChange={(e) => setExcelFile(e.target.files?.[0] || null)} className="mt-1 block w-full text-xs" />
            </div>
            <button className="w-full py-2.5 rounded-xl bg-[#2563EB] text-white text-sm font-semibold">
              Send Broadcast Now
            </button>
          </form>
        </div>
      )}

      {ruleOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <form
            onSubmit={handleCreateRule}
            className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-3 shadow-xl"
          >
            <div className="flex justify-between items-center">
              <h3 className="font-bold">Add Auto-Responder</h3>
              <button type="button" onClick={() => setRuleOpen(false)}><X className="w-4 h-4" /></button>
            </div>
            <input required placeholder="Rule Name" value={ruleForm.name} onChange={(e) => setRuleForm({ ...ruleForm, name: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm" />
            <select value={ruleForm.trigger_type} onChange={(e) => setRuleForm({ ...ruleForm, trigger_type: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm">
              <option value="KEYWORD">Keyword Match</option>
              <option value="WELCOME">Welcome Message</option>
              <option value="AWAY">Away Message</option>
            </select>
            {ruleForm.trigger_type === "KEYWORD" && (
              <input placeholder="Keywords (comma-separated)" value={ruleForm.keywords} onChange={(e) => setRuleForm({ ...ruleForm, keywords: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm" />
            )}
            <textarea required rows={3} placeholder="Auto-reply message..." value={ruleForm.reply_text} onChange={(e) => setRuleForm({ ...ruleForm, reply_text: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-300 text-sm" />
            <button className="w-full py-2.5 rounded-xl bg-[#2563EB] text-white text-sm font-semibold">
              Save Rule
            </button>
          </form>
        </div>
      )}
    </AppShell>
  );
}
