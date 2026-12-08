"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  CheckCircle2,
  Download,
  PhoneCall,
  Share,
  ShieldCheck,
  Smartphone,
  Zap,
} from "lucide-react";

export default function DownloadAppPage() {
  const [deferredPrompt, setDeferredPrompt] = useState<any>(null);
  const [installed, setInstalled] = useState(false);
  const [apkAvailable, setApkAvailable] = useState(false);
  const [installHint, setInstallHint] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;

    if (window.matchMedia("(display-mode: standalone)").matches) {
      setInstalled(true);
    }

    const onBeforeInstall = (e: Event) => {
      e.preventDefault();
      setDeferredPrompt(e);
    };
    const onAppInstalled = () => {
      setInstalled(true);
      setDeferredPrompt(null);
    };

    window.addEventListener("beforeinstallprompt", onBeforeInstall);
    window.addEventListener("appinstalled", onAppInstalled);

    fetch("/PulseDesk_CRM.apk", { method: "HEAD" })
      .then((res) => {
        const ct = res.headers.get("content-type") || "";
        if (res.ok && !ct.includes("text/html")) {
          setApkAvailable(true);
        }
      })
      .catch(() => {});

    return () => {
      window.removeEventListener("beforeinstallprompt", onBeforeInstall);
      window.removeEventListener("appinstalled", onAppInstalled);
    };
  }, []);

  const handleInstallClick = async () => {
    if (deferredPrompt) {
      deferredPrompt.prompt();
      const choice = await deferredPrompt.userChoice;
      if (choice?.outcome === "accepted") {
        setInstalled(true);
      }
      setDeferredPrompt(null);
    } else {
      setInstallHint(
        "Chrome menu (⋮) par tap karein aur 'Install app' ya 'Add to Home screen' select karein."
      );
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-[#0B1120] text-slate-900 dark:text-slate-100 flex flex-col items-center justify-center p-4 sm:p-6">
      <div className="w-full max-w-lg bg-white dark:bg-[#131C31] rounded-3xl border border-slate-200 dark:border-slate-800 shadow-xl p-6 sm:p-8 space-y-6">
        <div className="flex items-center justify-between">
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-[#2563EB]"
          >
            <ArrowLeft className="w-4 h-4" /> Back to CRM
          </Link>
          <span className="px-2.5 py-1 rounded-full bg-blue-50 dark:bg-blue-950/60 text-[#2563EB] dark:text-blue-300 text-[11px] font-bold">
            v1.2.5 • Auto-Update App
          </span>
        </div>

        <div className="flex items-center gap-4">
          <div className="w-14 h-14 rounded-2xl bg-[#2563EB] text-white flex items-center justify-center shadow-lg shrink-0">
            <PhoneCall className="w-7 h-7" />
          </div>
          <div>
            <h1 className="text-xl font-bold tracking-tight">PulseDesk CRM Mobile</h1>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Direct Phone SIM Calling • Auto-Stop Call Timer • Live WhatsApp Inbox
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
          <div className="p-3 rounded-2xl bg-slate-50 dark:bg-[#0F172A] border border-slate-200/70 dark:border-slate-800 flex items-center gap-2">
            <Smartphone className="w-4 h-4 text-emerald-500 shrink-0" />
            <span className="font-medium">Direct SIM Dialer</span>
          </div>
          <div className="p-3 rounded-2xl bg-slate-50 dark:bg-[#0F172A] border border-slate-200/70 dark:border-slate-800 flex items-center gap-2">
            <Zap className="w-4 h-4 text-[#2563EB] shrink-0" />
            <span className="font-medium">&lt; 1 MB Fast App</span>
          </div>
          <div className="p-3 rounded-2xl bg-slate-50 dark:bg-[#0F172A] border border-slate-200/70 dark:border-slate-800 flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-indigo-500 shrink-0" />
            <span className="font-medium">Safe Login Session</span>
          </div>
        </div>

        {installed ? (
          <div className="p-4 rounded-2xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-900 flex items-center gap-3 text-emerald-800 dark:text-emerald-300 text-sm font-semibold">
            <CheckCircle2 className="w-5 h-5 shrink-0" />
            <span>PulseDesk CRM aapke phone me installed hai!</span>
          </div>
        ) : (
          <div className="space-y-3">
            <button
              type="button"
              onClick={handleInstallClick}
              className="w-full py-3.5 px-4 rounded-2xl bg-[#2563EB] hover:bg-blue-700 text-white text-sm font-bold flex items-center justify-center gap-2 shadow-md transition"
            >
              <Download className="w-4 h-4" />
              Install Mobile App (Android / Chrome)
            </button>

            {apkAvailable && (
              <a
                href="/PulseDesk_CRM.apk"
                download="PulseDesk_CRM.apk"
                className="w-full py-3 px-4 rounded-2xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-bold flex items-center justify-center gap-2 shadow-sm transition"
              >
                <Smartphone className="w-4 h-4" />
                Download Android APK (PulseDesk_CRM.apk)
              </a>
            )}

            {installHint && (
              <div className="p-3 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-900 text-amber-800 dark:text-amber-300 text-xs font-medium">
                {installHint}
              </div>
            )}
          </div>
        )}

        <div className="space-y-3 pt-2 border-t border-slate-200 dark:border-slate-800 text-xs text-slate-600 dark:text-slate-300">
          <div className="font-bold text-slate-800 dark:text-slate-100">
            Phone me Install karne ke 2 Easy Steps:
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#0F172A] space-y-1">
            <div className="font-semibold text-slate-900 dark:text-white">
              Android Phone (Chrome / APK):
            </div>
            <p>
              Upar <b>Install Mobile App</b> button dabayein (ya Chrome ke <b>⋮</b> menu se{" "}
              <b>Install app</b> dabayein). Bina browser URL bar ke full-screen app khulegi aur har
              update apne aap sync hoga.
            </p>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#0F172A] space-y-1">
            <div className="font-semibold text-slate-900 dark:text-white inline-flex items-center gap-1">
              iPhone (Safari): <Share className="w-3.5 h-3.5 text-[#2563EB]" />
            </div>
            <p>
              Safari me niche <b>Share</b> button dabayein aur <b>Add to Home Screen</b> tap karein.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 pt-1">
          <Link
            href="/login/agent"
            className="py-2.5 px-3 rounded-xl border border-slate-200 dark:border-slate-700 text-center text-xs font-semibold hover:bg-slate-50 dark:hover:bg-slate-800"
          >
            Agent Login
          </Link>
          <Link
            href="/login/admin"
            className="py-2.5 px-3 rounded-xl border border-slate-200 dark:border-slate-700 text-center text-xs font-semibold hover:bg-slate-50 dark:hover:bg-slate-800"
          >
            Admin Login
          </Link>
        </div>
      </div>
    </div>
  );
}
