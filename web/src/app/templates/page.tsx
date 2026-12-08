"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  Bold,
  Bookmark,
  FileText,
  Image as ImageIcon,
  Italic,
  Plus,
  RefreshCw,
  Send,
  Strikethrough,
  Trash2,
  Upload,
  Video,
  X,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { FormattedWhatsAppText } from "@/components/FormattedWhatsAppText";
import { apiFetch } from "@/lib/api";

interface BuilderButton {
  type: "QUICK_REPLY" | "URL" | "PHONE_NUMBER";
  text: string;
  value?: string;
}

export default function TemplatesPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "ADMIN" || user?.role === "MANAGER";

  const [templates, setTemplates] = useState<any[]>([]);
  const [builderOpen, setBuilderOpen] = useState(true);
  const [busy, setBusy] = useState(false);
  const [uploadingMedia, setUploadingMedia] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Template Builder state
  const [name, setName] = useState("");
  const [category, setCategory] = useState("UTILITY");
  const [headerType, setHeaderType] = useState("NONE");
  const [headerText, setHeaderText] = useState("");
  const [headerMediaUrl, setHeaderMediaUrl] = useState<string | null>(null);
  const [headerMediaFilename, setHeaderMediaFilename] = useState<string | null>(null);
  const [bodyText, setBodyText] = useState("");
  const [footerText, setFooterText] = useState("");
  const [buttons, setButtons] = useState<BuilderButton[]>([]);
  const [allowedForAgents, setAllowedForAgents] = useState(true);
  const [savedFooters, setSavedFooters] = useState<string[]>([]);
  const [defaultFooter, setDefaultFooter] = useState<string>("");
  const bodyRef = useRef<HTMLTextAreaElement | null>(null);
  const draftLoadedRef = useRef(false);

  const applyFormat = (marker: "*" | "_" | "~") => {
    const el = bodyRef.current;
    if (!el) {
      setBodyText((prev) => `${prev}${marker}bold text${marker}`);
      return;
    }
    const start = el.selectionStart ?? bodyText.length;
    const end = el.selectionEnd ?? bodyText.length;
    const selected = bodyText.slice(start, end);
    const placeholder = marker === "*" ? "bold text" : marker === "_" ? "italic text" : "strike text";
    const inner = selected || placeholder;
    const wrapped =
      selected.startsWith(marker) && selected.endsWith(marker) && selected.length > 2
        ? selected.slice(1, -1)
        : `${marker}${inner}${marker}`;
    const updated = bodyText.slice(0, start) + wrapped + bodyText.slice(end);
    setBodyText(updated);
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start, start + wrapped.length);
    });
  };

  const insertNextVariable = () => {
    const matches = Array.from(bodyText.matchAll(/\{\{(\d+)\}\}/g)).map((m) => Number(m[1]));
    const nextIdx = matches.length ? Math.max(...matches) + 1 : 1;
    const token = `{{${nextIdx}}}`;
    const el = bodyRef.current;
    if (!el) {
      setBodyText((prev) => `${prev}${token}`);
      return;
    }
    const start = el.selectionStart ?? bodyText.length;
    const end = el.selectionEnd ?? bodyText.length;
    const updated = bodyText.slice(0, start) + token + bodyText.slice(end);
    setBodyText(updated);
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start + token.length, start + token.length);
    });
  };

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 2800);
  };

  const load = async () => {
    const res = await apiFetch("/whatsapp/templates");
    setTemplates(res.items || []);
  };

  useEffect(() => {
    if (!user) return;
    load();
    if (typeof window !== "undefined") {
      const keyPrefix = `pulsedesk_footer_${user.company_id || "default"}`;
      const draftKey = `pulsedesk_tpl_draft_${user.company_id || "default"}`;
      let defRaw = "";
      try {
        const listRaw = window.localStorage.getItem(`${keyPrefix}_list`);
        defRaw = window.localStorage.getItem(`${keyPrefix}_default`) || "";
        const parsedList = listRaw ? (JSON.parse(listRaw) as string[]) : [];
        setSavedFooters(Array.isArray(parsedList) ? parsedList : []);
        setDefaultFooter(defRaw);
      } catch {
        // ignore storage errors
      }

      try {
        const draftRaw = window.localStorage.getItem(draftKey);
        if (draftRaw) {
          const d = JSON.parse(draftRaw);
          if (typeof d.name === "string") setName(d.name);
          if (typeof d.category === "string") setCategory(d.category);
          if (typeof d.headerType === "string") setHeaderType(d.headerType);
          if (typeof d.headerText === "string") setHeaderText(d.headerText);
          if (d.headerMediaUrl !== undefined) setHeaderMediaUrl(d.headerMediaUrl);
          if (d.headerMediaFilename !== undefined) setHeaderMediaFilename(d.headerMediaFilename);
          if (typeof d.bodyText === "string") setBodyText(d.bodyText);
          setFooterText(typeof d.footerText === "string" && d.footerText ? d.footerText : defRaw);
          if (Array.isArray(d.buttons)) setButtons(d.buttons);
          if (typeof d.allowedForAgents === "boolean") setAllowedForAgents(d.allowedForAgents);
          if (typeof d.builderOpen === "boolean") setBuilderOpen(d.builderOpen);
        } else if (defRaw) {
          setFooterText(defRaw);
        }
      } catch {
        // ignore draft parse errors
      }
      draftLoadedRef.current = true;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user]);

  useEffect(() => {
    if (!user || !draftLoadedRef.current || typeof window === "undefined") return;
    const draftKey = `pulsedesk_tpl_draft_${user.company_id || "default"}`;
    try {
      window.localStorage.setItem(
        draftKey,
        JSON.stringify({
          name,
          category,
          headerType,
          headerText,
          headerMediaUrl,
          headerMediaFilename,
          bodyText,
          footerText,
          buttons,
          allowedForAgents,
          builderOpen,
        })
      );
    } catch {
      // ignore storage errors
    }
  }, [
    user,
    name,
    category,
    headerType,
    headerText,
    headerMediaUrl,
    headerMediaFilename,
    bodyText,
    footerText,
    buttons,
    allowedForAgents,
    builderOpen,
  ]);

  const persistFooters = (nextList: string[], nextDefault: string) => {
    setSavedFooters(nextList);
    setDefaultFooter(nextDefault);
    if (typeof window !== "undefined" && user) {
      const keyPrefix = `pulsedesk_footer_${user.company_id || "default"}`;
      window.localStorage.setItem(`${keyPrefix}_list`, JSON.stringify(nextList));
      window.localStorage.setItem(`${keyPrefix}_default`, nextDefault);
    }
  };

  const handleSaveFooter = () => {
    const val = footerText.trim();
    if (!val) return;
    const nextList = savedFooters.includes(val) ? savedFooters : [val, ...savedFooters];
    persistFooters(nextList, val);
    showToast(`Saved default footer: "${val}"`);
  };

  const handleRemoveSavedFooter = (val: string) => {
    const nextList = savedFooters.filter((f) => f !== val);
    const nextDef = defaultFooter === val ? nextList[0] || "" : defaultFooter;
    persistFooters(nextList, nextDef);
  };

  const resetBuilder = () => {
    setName("");
    setCategory("UTILITY");
    setHeaderType("NONE");
    setHeaderText("");
    setHeaderMediaUrl(null);
    setHeaderMediaFilename(null);
    setBodyText("");
    setFooterText(defaultFooter || "");
    setButtons([]);
    setAllowedForAgents(true);
    setError(null);
    if (typeof window !== "undefined" && user) {
      window.localStorage.removeItem(`pulsedesk_tpl_draft_${user.company_id || "default"}`);
    }
  };

  const handleHeaderMediaUpload = async (file: File) => {
    setError(null);
    setUploadingMedia(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const up = await apiFetch("/whatsapp/media/upload", {
        method: "POST",
        body: fd,
      });
      setHeaderMediaUrl(up.media_url);
      setHeaderMediaFilename(up.filename);
      showToast(`Uploaded ${up.filename}`);
    } catch (e: any) {
      setError(e.message || "Media upload failed");
    } finally {
      setUploadingMedia(false);
    }
  };

  const handleSync = async () => {
    await apiFetch("/whatsapp/templates/sync", { method: "POST" });
    await load();
    showToast("Templates synced from Meta");
  };

  const handleToggleAgent = async (t: any) => {
    await apiFetch(`/whatsapp/templates/${t.id}`, {
      method: "PATCH",
      body: JSON.stringify({ allowed_for_agents: !t.allowed_for_agents }),
    });
    load();
  };

  const handleSubmitDraft = async (id: string) => {
    const res = await apiFetch(`/whatsapp/templates/${id}/submit`, { method: "POST" });
    await load();
    showToast(`Template submitted (${res.status})`);
  };

  const addButton = () => {
    if (buttons.length >= 3) return;
    setButtons((prev) => [...prev, { type: "QUICK_REPLY", text: "", value: "" }]);
  };

  const updateButton = (idx: number, patch: Partial<BuilderButton>) => {
    setButtons((prev) => prev.map((b, i) => (i === idx ? { ...b, ...patch } : b)));
  };

  const removeButton = (idx: number) => {
    setButtons((prev) => prev.filter((_, i) => i !== idx));
  };

  const saveTemplate = async (saveAsDraft: boolean) => {
    if (!name.trim() || !bodyText.trim()) {
      setError("Template name and body text are required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch("/whatsapp/templates", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          language: "en_US",
          category,
          header_type: headerType,
          header_text: headerType === "TEXT" ? headerText : undefined,
          header_media_url: ["IMAGE", "VIDEO", "PDF"].includes(headerType)
            ? headerMediaUrl
            : undefined,
          header_media_filename: ["IMAGE", "VIDEO", "PDF"].includes(headerType)
            ? headerMediaFilename
            : undefined,
          body_text: bodyText,
          footer_text: footerText || undefined,
          buttons: buttons.filter((b) => b.text.trim()),
          allowed_for_agents: allowedForAgents,
          save_as_draft: saveAsDraft,
        }),
      });
      resetBuilder();
      setBuilderOpen(false);
      await load();
      showToast(
        saveAsDraft
          ? `Draft '${res.name}' saved`
          : `Template '${res.name}' submitted (${res.status})`
      );
    } catch (e: any) {
      setError(e.message || "Failed to save template");
    } finally {
      setBusy(false);
    }
  };

  const mediaAccept =
    headerType === "IMAGE"
      ? "image/*"
      : headerType === "VIDEO"
      ? "video/mp4,video/webm,video/quicktime,video/*"
      : "application/pdf";

  return (
    <AppShell>
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-xl bg-slate-900 text-white text-xs font-semibold shadow-lg">
          {toast}
        </div>
      )}

      <div className="space-y-6">
        {/* Page Header */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-2xl font-bold tracking-tight">WhatsApp Templates</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Build templates, preview live rendering, submit to Meta, and manage agent access.
            </p>
          </div>
          {isAdmin && (
            <div className="flex items-center gap-2.5">
              <button
                onClick={handleSync}
                className="px-4 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-semibold flex items-center gap-1.5 shadow-sm hover:bg-slate-50"
              >
                <RefreshCw className="w-3.5 h-3.5" /> Sync from Meta
              </button>
              <button
                onClick={() => setBuilderOpen(true)}
                className="px-4 py-2 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold flex items-center gap-1.5 shadow-sm"
              >
                <Plus className="w-4 h-4" /> Create Template
              </button>
            </div>
          )}
        </div>

        {/* Inline Template Builder Card */}
        {isAdmin && builderOpen && (
          <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm p-6">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
              {/* Left Form */}
              <div className="lg:col-span-6 space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                    Template Builder
                  </h3>
                  <span className="text-[11px] text-emerald-600 dark:text-emerald-400 font-medium">
                    Auto-saved on refresh
                  </span>
                </div>

                {error && (
                  <div className="p-2.5 rounded-xl bg-red-50 text-red-700 text-xs font-semibold">
                    {error}
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <input
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Template name (e.g. donation_appeal_1)"
                    className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs outline-none focus:ring-2 focus:ring-blue-500"
                  />
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs outline-none"
                  >
                    <option value="UTILITY">UTILITY</option>
                    <option value="MARKETING">MARKETING</option>
                    <option value="AUTHENTICATION">AUTHENTICATION</option>
                  </select>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 items-center">
                  <select
                    value={headerType}
                    onChange={(e) => {
                      setHeaderType(e.target.value);
                      setHeaderMediaUrl(null);
                      setHeaderMediaFilename(null);
                    }}
                    className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs font-medium outline-none"
                  >
                    <option value="NONE">No Header</option>
                    <option value="TEXT">Text Header</option>
                    <option value="IMAGE">Image Header</option>
                    <option value="VIDEO">Video Header</option>
                    <option value="PDF">Document (PDF) Header</option>
                  </select>

                  {headerType === "TEXT" && (
                    <input
                      value={headerText}
                      onChange={(e) => setHeaderText(e.target.value)}
                      placeholder="Header title text..."
                      className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs outline-none"
                    />
                  )}

                  {["IMAGE", "VIDEO", "PDF"].includes(headerType) && (
                    <div className="flex items-center gap-2">
                      <label className="flex-1 px-3 py-2 rounded-xl border border-dashed border-[#2563EB] bg-blue-50/70 dark:bg-blue-950/30 text-[#2563EB] text-xs font-semibold cursor-pointer flex items-center justify-center gap-1.5 hover:bg-blue-100/70 transition">
                        <Upload className="w-3.5 h-3.5" />
                        <span>
                          {uploadingMedia
                            ? "Uploading..."
                            : headerMediaFilename
                            ? headerMediaFilename
                            : `Upload ${headerType === "IMAGE" ? "Image" : headerType === "VIDEO" ? "Video" : "PDF"}`}
                        </span>
                        <input
                          type="file"
                          accept={mediaAccept}
                          disabled={uploadingMedia}
                          className="hidden"
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) handleHeaderMediaUpload(f);
                          }}
                        />
                      </label>
                      {headerMediaUrl && (
                        <button
                          type="button"
                          onClick={() => {
                            setHeaderMediaUrl(null);
                            setHeaderMediaFilename(null);
                          }}
                          title="Remove uploaded media"
                          className="p-2 rounded-xl border border-slate-200 hover:bg-red-50 text-red-500"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  )}
                </div>

                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                    <label className="text-xs font-medium text-slate-600 dark:text-slate-300">
                      Body (use {"{{1}}"}, {"{{2}}"} for variables)
                    </label>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => applyFormat("*")}
                        title="Bold (Ctrl+B)"
                        className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-blue-50 hover:border-blue-300 text-slate-700 dark:text-slate-200 transition"
                      >
                        <Bold className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => applyFormat("_")}
                        title="Italic (Ctrl+I)"
                        className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-blue-50 hover:border-blue-300 text-slate-700 dark:text-slate-200 transition"
                      >
                        <Italic className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => applyFormat("~")}
                        title="Strikethrough"
                        className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-blue-50 hover:border-blue-300 text-slate-700 dark:text-slate-200 transition"
                      >
                        <Strikethrough className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={insertNextVariable}
                        className="px-2 py-1 rounded-lg border border-blue-200 bg-blue-50 dark:bg-blue-950/40 text-[#2563EB] text-[11px] font-semibold hover:bg-blue-100 transition"
                      >
                        + Variable
                      </button>
                    </div>
                  </div>
                  <textarea
                    ref={bodyRef}
                    rows={5}
                    value={bodyText}
                    onChange={(e) => setBodyText(e.target.value)}
                    onKeyDown={(e) => {
                      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
                        e.preventDefault();
                        applyFormat("*");
                      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "i") {
                        e.preventDefault();
                        applyFormat("_");
                      }
                    }}
                    placeholder="Hi {{1}}, your order #{{2}} has been shipped!"
                    className="w-full px-3 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs outline-none focus:ring-2 focus:ring-blue-500"
                  />
                  <div className="text-[11px] text-slate-400 mt-1">
                    Select text and click <b>B</b> (or press Ctrl+B) for *bold*, _italic_, ~strikethrough~
                  </div>
                </div>

                <div className="space-y-2">
                  <div className="flex items-center gap-2">
                    <input
                      value={footerText}
                      onChange={(e) => setFooterText(e.target.value)}
                      placeholder="Footer text (optional)"
                      className="flex-1 px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs outline-none focus:ring-2 focus:ring-blue-500"
                    />
                    <button
                      type="button"
                      onClick={handleSaveFooter}
                      disabled={!footerText.trim()}
                      title="Save & auto-fill this footer for future templates"
                      className="px-3 py-2 rounded-xl border border-blue-200 dark:border-blue-800 bg-blue-50/70 dark:bg-blue-950/30 text-[#2563EB] text-xs font-semibold inline-flex items-center gap-1.5 hover:bg-blue-100/70 disabled:opacity-40 whitespace-nowrap transition"
                    >
                      <Bookmark className="w-3.5 h-3.5" />
                      {defaultFooter && defaultFooter === footerText.trim() ? "Saved Default" : "Save Footer"}
                    </button>
                  </div>
                  {savedFooters.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] text-slate-400">Saved:</span>
                      {savedFooters.map((sf) => {
                        const isActive = footerText.trim() === sf;
                        return (
                          <div
                            key={sf}
                            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-medium border ${
                              isActive
                                ? "bg-blue-50 border-[#2563EB] text-[#2563EB]"
                                : "bg-slate-50 dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300"
                            }`}
                          >
                            <button
                              type="button"
                              onClick={() => {
                                setFooterText(sf);
                                persistFooters(savedFooters, sf);
                              }}
                              className="hover:underline"
                            >
                              {sf}
                            </button>
                            <button
                              type="button"
                              onClick={() => handleRemoveSavedFooter(sf)}
                              title="Remove saved footer"
                              className="text-slate-400 hover:text-red-500 ml-0.5"
                            >
                              <X className="w-3 h-3" />
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                {/* Buttons (max 3) */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                      Buttons (max 3)
                    </span>
                    <button
                      type="button"
                      onClick={addButton}
                      disabled={buttons.length >= 3}
                      className="text-xs font-semibold text-[#2563EB] hover:underline disabled:opacity-40"
                    >
                      + Add Button
                    </button>
                  </div>

                  {buttons.map((b, idx) => (
                    <div key={idx} className="flex items-center gap-2">
                      <select
                        value={b.type}
                        onChange={(e) => updateButton(idx, { type: e.target.value as any })}
                        className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
                      >
                        <option value="QUICK_REPLY">Quick Reply</option>
                        <option value="URL">Visit URL</option>
                        <option value="PHONE_NUMBER">Call Phone</option>
                      </select>
                      <input
                        value={b.text}
                        onChange={(e) => updateButton(idx, { text: e.target.value })}
                        placeholder="Button label"
                        className="flex-1 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
                      />
                      {b.type !== "QUICK_REPLY" && (
                        <input
                          value={b.value || ""}
                          onChange={(e) => updateButton(idx, { value: e.target.value })}
                          placeholder={b.type === "URL" ? "https://..." : "+91..."}
                          className="w-32 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
                        />
                      )}
                      <button
                        type="button"
                        onClick={() => removeButton(idx)}
                        className="p-1.5 rounded-lg text-red-500 hover:bg-red-50"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))}
                </div>

                <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={allowedForAgents}
                    onChange={(e) => setAllowedForAgents(e.target.checked)}
                  />
                  Allow telecalling agents to use this template
                </label>

                <div className="flex flex-wrap items-center gap-2.5 pt-1">
                  <button
                    type="button"
                    disabled={busy || uploadingMedia}
                    onClick={() => saveTemplate(false)}
                    className="px-4 py-2 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold shadow-sm flex items-center gap-1.5"
                  >
                    <Send className="w-3.5 h-3.5" /> Save &amp; Submit
                  </button>
                  <button
                    type="button"
                    disabled={busy || uploadingMedia}
                    onClick={() => saveTemplate(true)}
                    className="px-4 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 text-xs font-semibold"
                  >
                    Save Draft Template
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      resetBuilder();
                      setBuilderOpen(false);
                    }}
                    className="px-4 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-300 text-xs font-semibold"
                  >
                    Cancel
                  </button>
                </div>
              </div>

              {/* Right Live Preview */}
              <div className="lg:col-span-6">
                <div className="rounded-2xl bg-slate-50 dark:bg-slate-950 border border-slate-200/80 dark:border-slate-800 p-4 space-y-2">
                  <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200/70 dark:border-slate-800 overflow-hidden shadow-sm">
                    {headerType === "IMAGE" && (
                      headerMediaUrl ? (
                        <img
                          src={headerMediaUrl}
                          alt={headerMediaFilename || "Template image"}
                          className="w-full h-auto max-h-96 object-contain bg-slate-100 dark:bg-slate-800"
                        />
                      ) : (
                        <label className="h-32 bg-slate-100 dark:bg-slate-800/60 flex flex-col items-center justify-center text-xs text-slate-500 gap-1.5 cursor-pointer hover:bg-blue-50/70 transition">
                          <ImageIcon className="w-6 h-6 text-slate-400" />
                          <span className="font-medium text-[#2563EB]">
                            Click to upload Image (Original Format)
                          </span>
                          <input
                            type="file"
                            accept="image/*"
                            className="hidden"
                            onChange={(e) => {
                              const f = e.target.files?.[0];
                              if (f) handleHeaderMediaUpload(f);
                            }}
                          />
                        </label>
                      )
                    )}

                    {headerType === "VIDEO" && (
                      headerMediaUrl ? (
                        <video
                          controls
                          src={headerMediaUrl}
                          className="w-full h-auto max-h-96 bg-black"
                        />
                      ) : (
                        <label className="h-32 bg-slate-100 dark:bg-slate-800/60 flex flex-col items-center justify-center text-xs text-slate-500 gap-1.5 cursor-pointer hover:bg-blue-50/70 transition">
                          <Video className="w-6 h-6 text-slate-400" />
                          <span className="font-medium text-[#2563EB]">
                            Click to upload Video (Original Format)
                          </span>
                          <input
                            type="file"
                            accept="video/*"
                            className="hidden"
                            onChange={(e) => {
                              const f = e.target.files?.[0];
                              if (f) handleHeaderMediaUpload(f);
                            }}
                          />
                        </label>
                      )
                    )}

                    {headerType === "PDF" && (
                      headerMediaUrl ? (
                        <div className="p-3 bg-blue-50 dark:bg-blue-950/40 border-b border-blue-100 flex items-center gap-2 text-xs text-[#2563EB] font-semibold">
                          <FileText className="w-4 h-4" />
                          <span>{headerMediaFilename}</span>
                        </div>
                      ) : (
                        <label className="p-4 bg-slate-100 dark:bg-slate-800/60 flex items-center justify-center text-xs text-[#2563EB] gap-1.5 font-medium cursor-pointer hover:bg-blue-50/70 transition">
                          <FileText className="w-4 h-4" /> Click to upload PDF Document
                          <input
                            type="file"
                            accept="application/pdf"
                            className="hidden"
                            onChange={(e) => {
                              const f = e.target.files?.[0];
                              if (f) handleHeaderMediaUpload(f);
                            }}
                          />
                        </label>
                      )
                    )}

                    <div className="p-4 space-y-2">
                      {headerType === "TEXT" && headerText && (
                        <div className="text-sm font-bold text-slate-900 dark:text-white">
                          {headerText}
                        </div>
                      )}

                      <p
                        className={`text-xs leading-relaxed ${
                          bodyText.trim()
                            ? "text-slate-800 dark:text-slate-200"
                            : "text-slate-400"
                        }`}
                      >
                        {bodyText.trim() ? (
                          <FormattedWhatsAppText text={bodyText} />
                        ) : (
                          "Your message body preview appears here..."
                        )}
                      </p>

                      {footerText.trim() && (
                        <div className="text-[11px] text-slate-400 pt-1">{footerText}</div>
                      )}
                    </div>
                  </div>

                  {buttons.filter((b) => b.text.trim()).length > 0 && (
                    <div className="space-y-1.5">
                      {buttons
                        .filter((b) => b.text.trim())
                        .map((b, i) => (
                          <div
                            key={i}
                            className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 py-2 px-3 text-center text-xs font-semibold text-[#2563EB]"
                          >
                            {b.text}
                          </div>
                        ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Saved & Synced Templates Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {templates.map((t) => (
            <div
              key={t.id}
              className="bg-white dark:bg-slate-900 rounded-2xl p-5 border border-slate-200/80 dark:border-slate-800 shadow-sm space-y-3"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-bold text-sm">{t.name}</div>
                  <div className="text-xs text-slate-400">
                    {t.category} • {t.language} • {t.placeholder_count} variable(s)
                  </div>
                </div>
                <span
                  className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                    t.status === "APPROVED"
                      ? "bg-emerald-100 text-emerald-700"
                      : t.status === "PENDING"
                      ? "bg-amber-100 text-amber-700"
                      : t.status === "DRAFT"
                      ? "bg-slate-200 text-slate-700"
                      : "bg-red-100 text-red-700"
                  }`}
                >
                  {t.status}
                </span>
              </div>

              {t.header_media_url && t.header_type === "IMAGE" && (
                <img
                  src={t.header_media_url}
                  alt={t.header_media_filename || t.name}
                  className="w-full h-auto max-h-52 object-contain rounded-xl bg-slate-100 dark:bg-slate-800"
                />
              )}
              {t.header_media_url && t.header_type === "VIDEO" && (
                <video
                  controls
                  src={t.header_media_url}
                  className="w-full h-auto max-h-52 rounded-xl bg-black"
                />
              )}
              {t.header_media_url && t.header_type === "PDF" && (
                <a
                  href={t.header_media_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 text-xs text-[#2563EB] font-semibold underline"
                >
                  <FileText className="w-3.5 h-3.5" /> {t.header_media_filename || "Document.pdf"}
                </a>
              )}

              <div className="text-xs text-slate-600 dark:text-slate-300 bg-slate-50 dark:bg-slate-800/40 p-3 rounded-xl space-y-1">
                {t.header_text && <div className="font-bold">{t.header_text}</div>}
                <p>
                  <FormattedWhatsAppText text={t.body_text || ""} />
                </p>
                {t.footer_text && <div className="text-[11px] text-slate-400">{t.footer_text}</div>}
              </div>

              {t.buttons?.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {t.buttons.map((b: any, i: number) => (
                    <span
                      key={i}
                      className="px-2.5 py-1 rounded-lg bg-blue-50 text-[#2563EB] text-[11px] font-semibold"
                    >
                      {b.text}
                    </span>
                  ))}
                </div>
              )}

              {isAdmin && (
                <div className="flex items-center justify-between text-xs pt-1">
                  <div className="flex items-center gap-2">
                    <span className="text-slate-500">Agent Access:</span>
                    <button
                      onClick={() => handleToggleAgent(t)}
                      className={`px-3 py-1 rounded-lg font-semibold ${
                        t.allowed_for_agents
                          ? "bg-blue-50 text-[#2563EB]"
                          : "bg-slate-100 text-slate-500"
                      }`}
                    >
                      {t.allowed_for_agents ? "Allowed" : "Admin Only"}
                    </button>
                  </div>

                  {t.status === "DRAFT" && (
                    <button
                      onClick={() => handleSubmitDraft(t.id)}
                      className="px-3 py-1 rounded-lg bg-[#2563EB] text-white font-semibold"
                    >
                      Submit to Meta
                    </button>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </AppShell>
  );
}
