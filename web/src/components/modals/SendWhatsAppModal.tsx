"use client";

import React, { useEffect, useState } from "react";
import { MessageSquare, Send, X } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { FormattedWhatsAppText } from "@/components/FormattedWhatsAppText";
import { apiFetch } from "@/lib/api";

export function SendWhatsAppModal({
  open,
  leadId,
  leadName,
  onClose,
  onSent,
}: {
  open: boolean;
  leadId: string | null;
  leadName: string;
  onClose: () => void;
  onSent?: () => void;
}) {
  const { user } = useAuth();
  const [templates, setTemplates] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setErr(null);
    apiFetch("/whatsapp/templates?only_approved=true")
      .then((res) => {
        const items = res.items || [];
        setTemplates(items);
        if (items[0]) {
          setSelectedId(items[0].id);
        }
      })
      .catch(() => {});
  }, [open]);

  if (!open || !leadId) return null;

  const activeTpl = templates.find((t) => t.id === selectedId);
  const autoVars = [
    leadName || "Customer",
    user?.company_name || "our team",
    "today",
  ];
  const resolvedVars = activeTpl
    ? Array.from({ length: activeTpl.placeholder_count || 0 }).map(
        (_, i) => autoVars[i] || `Detail ${i + 1}`
      )
    : [];

  const previewText = activeTpl
    ? activeTpl.body_text.replace(/\{\{(\d+)\}\}/g, (_: string, n: string) => {
        const val = resolvedVars[Number(n) - 1];
        return val || `{{${n}}}`;
      })
    : "";

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTpl) return;
    setBusy(true);
    setErr(null);
    try {
      await apiFetch("/whatsapp/send-template", {
        method: "POST",
        body: JSON.stringify({
          lead_id: leadId,
          template_id: activeTpl.id,
          variables: resolvedVars,
        }),
      });
      onSent?.();
      onClose();
    } catch (e: any) {
      setErr(e?.message || "Failed to send template");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
      <form
        onSubmit={handleSend}
        className="w-full max-w-lg bg-white dark:bg-slate-900 rounded-2xl p-6 space-y-4 shadow-2xl border border-slate-200 dark:border-slate-800"
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <MessageSquare className="w-5 h-5 text-[#2563EB]" />
            <div>
              <h3 className="font-bold text-sm">Send WhatsApp Template</h3>
              <p className="text-xs text-slate-500">To: {leadName}</p>
            </div>
          </div>
          <button type="button" onClick={onClose}>
            <X className="w-4 h-4" />
          </button>
        </div>

        {err && (
          <div className="p-3 rounded-xl bg-red-50 text-red-700 text-xs font-semibold">
            {err}
          </div>
        )}

        <div>
          <label className="block text-xs font-semibold mb-1">Approved Template</label>
          <select
            value={selectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
          >
            {templates.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} ({t.category})
              </option>
            ))}
          </select>
        </div>

        {activeTpl && (
          <div className="p-3.5 rounded-xl bg-[#EFF6FF] dark:bg-blue-950/30 border border-blue-200 dark:border-blue-900 text-xs space-y-1">
            <div className="font-bold text-[#2563EB] uppercase text-[10px]">Live Preview</div>
            <p className="text-slate-800 dark:text-slate-200">
              <FormattedWhatsAppText text={previewText} />
            </p>
          </div>
        )}

        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold"
          >
            Cancel
          </button>
          <button
            disabled={busy || !activeTpl}
            className="px-4 py-2 rounded-xl bg-[#2563EB] text-white text-xs font-semibold flex items-center gap-1.5"
          >
            <Send className="w-3.5 h-3.5" /> {busy ? "Sending..." : "Send Template"}
          </button>
        </div>
      </form>
    </div>
  );
}
