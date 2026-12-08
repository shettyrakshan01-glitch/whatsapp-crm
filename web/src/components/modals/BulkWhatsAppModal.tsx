"use client";

import React, { useEffect, useMemo, useState } from "react";
import { FileText, Megaphone, Search, Send, Users, X } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { FormattedWhatsAppText } from "@/components/FormattedWhatsAppText";
import { apiFetch } from "@/lib/api";

export interface BulkLeadItem {
  id: string;
  name: string;
  phone?: string;
}

export function BulkWhatsAppModal({
  open,
  initialLeads = [],
  onClose,
  onSent,
}: {
  open: boolean;
  initialLeads?: BulkLeadItem[];
  onClose: () => void;
  onSent?: (summary: {
    total: number;
    sent: number;
    skipped_blocked_or_optout: number;
    skipped_outside_24h: number;
    failed: number;
  }) => void;
}) {
  const { user } = useAuth();
  const [mode, setMode] = useState<"TEMPLATE" | "TEXT">("TEMPLATE");
  const [templates, setTemplates] = useState<any[]>([]);
  const [selectedTplId, setSelectedTplId] = useState("");
  const [messageText, setMessageText] = useState("");
  const [allLeads, setAllLeads] = useState<BulkLeadItem[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [leadSearch, setLeadSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setErr(null);
    setLeadSearch("");
    setSelectedIds(initialLeads.map((l) => l.id));

    apiFetch("/whatsapp/templates?only_approved=true")
      .then((res) => {
        const items = res.items || [];
        setTemplates(items);
        if (items[0]) setSelectedTplId(items[0].id);
      })
      .catch(() => {});

    apiFetch("/leads?page_size=200")
      .then((res) => {
        const mapped: BulkLeadItem[] = (res.items || []).map((l: any) => ({
          id: l.id,
          name: l.name,
          phone: l.phone,
        }));
        setAllLeads(mapped);
      })
      .catch(() => {});
  }, [open, initialLeads]);

  const poolLeads = useMemo(() => {
    const map = new Map<string, BulkLeadItem>();
    for (const l of initialLeads) map.set(l.id, l);
    for (const l of allLeads) {
      if (!map.has(l.id)) map.set(l.id, l);
    }
    const merged = Array.from(map.values());
    if (!leadSearch.trim()) return merged;
    const q = leadSearch.trim().toLowerCase();
    return merged.filter(
      (l) =>
        l.name.toLowerCase().includes(q) ||
        (l.phone || "").toLowerCase().includes(q)
    );
  }, [initialLeads, allLeads, leadSearch]);

  if (!open) return null;

  const activeTpl = templates.find((t) => t.id === selectedTplId);
  const sampleLeadName =
    poolLeads.find((l) => selectedIds.includes(l.id))?.name || "Customer";
  const autoVars = [sampleLeadName, user?.company_name || "our team", "today"];
  const previewBody = activeTpl
    ? activeTpl.body_text.replace(/\{\{(\d+)\}\}/g, (_: string, n: string) => {
        const idx = Number(n) - 1;
        return autoVars[idx] || `Detail ${n}`;
      })
    : "";

  const toggleLead = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedIds.length) {
      setErr("Select at least one recipient lead.");
      return;
    }
    if (mode === "TEMPLATE" && !selectedTplId) {
      setErr("Select an approved WhatsApp template.");
      return;
    }
    if (mode === "TEXT" && !messageText.trim()) {
      setErr("Enter a WhatsApp message to send.");
      return;
    }

    setBusy(true);
    setErr(null);
    try {
      const res = await apiFetch("/whatsapp/bulk-message", {
        method: "POST",
        body: JSON.stringify(
          mode === "TEMPLATE"
            ? { lead_ids: selectedIds, template_id: selectedTplId }
            : { lead_ids: selectedIds, message_text: messageText.trim() }
        ),
      });
      onSent?.(res);
      onClose();
    } catch (e: any) {
      setErr(e?.message || "Bulk send failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-2xl bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-4 shadow-2xl border border-slate-200 dark:border-slate-800 max-h-[90vh] overflow-y-auto"
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-emerald-50 dark:bg-emerald-950 text-emerald-600 flex items-center justify-center">
              <Megaphone className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-bold text-base">Bulk WhatsApp Message</h3>
              <p className="text-xs text-slate-500">
                {selectedIds.length} recipient lead(s) selected • Blocked &amp; opted-out leads are auto-skipped
              </p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="p-1 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800">
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Mode Tabs */}
        <div className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-slate-100 dark:bg-slate-800 text-xs font-semibold">
          <button
            type="button"
            onClick={() => setMode("TEMPLATE")}
            className={`py-2 rounded-lg transition ${
              mode === "TEMPLATE"
                ? "bg-white dark:bg-slate-900 text-[#2563EB] shadow-sm"
                : "text-slate-500"
            }`}
          >
            Approved Template (Anytime)
          </button>
          <button
            type="button"
            onClick={() => setMode("TEXT")}
            className={`py-2 rounded-lg transition ${
              mode === "TEXT"
                ? "bg-white dark:bg-slate-900 text-[#2563EB] shadow-sm"
                : "text-slate-500"
            }`}
          >
            Custom Text (24h Window)
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {/* Left: Recipients Picker */}
          <div className="border border-slate-200 dark:border-slate-800 rounded-xl p-3 space-y-2.5 flex flex-col">
            <div className="flex items-center justify-between text-xs font-semibold">
              <span className="flex items-center gap-1.5">
                <Users className="w-3.5 h-3.5 text-[#2563EB]" /> Recipients ({selectedIds.length}/{poolLeads.length})
              </span>
              <div className="flex gap-2 text-[11px]">
                <button
                  type="button"
                  onClick={() => setSelectedIds(poolLeads.map((l) => l.id))}
                  className="text-[#2563EB] hover:underline"
                >
                  Select All
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedIds([])}
                  className="text-slate-400 hover:underline"
                >
                  Clear
                </button>
              </div>
            </div>

            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
              <input
                value={leadSearch}
                onChange={(e) => setLeadSearch(e.target.value)}
                placeholder="Search leads..."
                className="w-full pl-8 pr-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs outline-none"
              />
            </div>

            <div className="max-h-52 overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800">
              {poolLeads.map((l) => {
                const checked = selectedIds.includes(l.id);
                return (
                  <label
                    key={l.id}
                    className="flex items-center gap-2 py-1.5 px-1 cursor-pointer text-xs hover:bg-slate-50 dark:hover:bg-slate-800/50 rounded"
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleLead(l.id)}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="font-medium truncate">{l.name}</div>
                      {l.phone && <div className="text-[11px] text-slate-400 truncate">{l.phone}</div>}
                    </div>
                  </label>
                );
              })}
            </div>
          </div>

          {/* Right: Message / Template Composer */}
          <div className="space-y-3">
            {mode === "TEMPLATE" ? (
              <>
                <div>
                  <label className="text-xs font-semibold text-slate-600 dark:text-slate-300 block mb-1">
                    Approved Template
                  </label>
                  <select
                    value={selectedTplId}
                    onChange={(e) => setSelectedTplId(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
                  >
                    {templates.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name} ({t.category})
                      </option>
                    ))}
                  </select>
                </div>

                {activeTpl && (
                  <div className="p-3 rounded-xl bg-emerald-50/70 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-900 space-y-2 text-xs">
                    {activeTpl.header_type === "IMAGE" && activeTpl.header_media_url && (
                      <img
                        src={activeTpl.header_media_url}
                        alt={activeTpl.header_media_filename || "Header"}
                        className="w-full h-auto max-h-36 object-contain rounded-lg bg-slate-100"
                      />
                    )}
                    {activeTpl.header_type === "PDF" && activeTpl.header_media_filename && (
                      <div className="inline-flex items-center gap-1.5 px-2 py-1 rounded bg-white dark:bg-slate-900 border border-slate-200 text-[11px]">
                        <FileText className="w-3.5 h-3.5 text-red-500" />
                        {activeTpl.header_media_filename}
                      </div>
                    )}
                    {activeTpl.header_type === "TEXT" && activeTpl.header_text && (
                      <div className="font-bold">{activeTpl.header_text}</div>
                    )}
                    <div className="text-slate-800 dark:text-slate-100">
                      <FormattedWhatsAppText text={previewBody} />
                    </div>
                    {activeTpl.footer_text && (
                      <div className="text-[11px] text-slate-500">{activeTpl.footer_text}</div>
                    )}
                  </div>
                )}
              </>
            ) : (
              <div>
                <label className="text-xs font-semibold text-slate-600 dark:text-slate-300 block mb-1">
                  Message Text (Only sent to leads with open 24h window)
                </label>
                <textarea
                  rows={6}
                  value={messageText}
                  onChange={(e) => setMessageText(e.target.value)}
                  placeholder="Type your WhatsApp bulk message..."
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            )}
          </div>
        </div>

        {err && <div className="text-xs text-red-600 font-semibold">{err}</div>}

        <div className="flex justify-end gap-2 pt-2 border-t border-slate-200 dark:border-slate-800">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-xl bg-slate-100 dark:bg-slate-800 text-xs font-semibold"
          >
            Cancel
          </button>
          <button
            disabled={busy || selectedIds.length === 0}
            className="px-5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-60"
          >
            <Send className="w-3.5 h-3.5" />
            {busy ? "Sending..." : `Send Bulk Message (${selectedIds.length})`}
          </button>
        </div>
      </form>
    </div>
  );
}
