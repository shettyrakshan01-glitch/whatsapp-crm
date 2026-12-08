"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Lock, Mail, Phone, ShieldCheck, UserCheck } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";

export function LoginView({ portal }: { portal: "admin" | "agent" }) {
  const { loginWithPortal } = useAuth();
  const [email, setEmail] = useState(
    portal === "admin" ? "admin@apex.com" : "rahul@apex.com"
  );
  const [password, setPassword] = useState(
    portal === "admin" ? "Admin@123" : "Agent@123"
  );
  const [companySlug, setCompanySlug] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await loginWithPortal(portal, email, password, companySlug);
    } catch (err: any) {
      setError(err.message || "Sign in failed");
    } finally {
      setBusy(false);
    }
  };

  const presets =
    portal === "admin"
      ? [
          { label: "Apex Admin", email: "admin@apex.com", pass: "Admin@123" },
          { label: "Apex Manager", email: "manager@apex.com", pass: "Manager@123" },
          { label: "BrightEdu Admin", email: "admin@brightedu.com", pass: "Admin@123" },
        ]
      : [
          { label: "Rahul (Apex)", email: "rahul@apex.com", pass: "Agent@123" },
          { label: "Priya (Apex)", email: "priya@apex.com", pass: "Agent@123" },
          { label: "Amit (BrightEdu)", email: "amit@brightedu.com", pass: "Agent@123" },
        ];

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-[#EFF6FF] via-white to-[#DBEAFE] dark:from-slate-950 dark:via-slate-900 dark:to-slate-950 p-4">
      <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl shadow-xl border border-slate-200/80 dark:border-slate-800 p-8 space-y-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-[#2563EB] text-white flex items-center justify-center shadow">
              <Phone className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-slate-900 dark:text-white">
                PulseDesk CRM
              </h1>
              <p className="text-xs text-slate-500">Telecalling + WhatsApp Cloud</p>
            </div>
          </div>

          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-blue-50 dark:bg-blue-950 text-[#2563EB]">
            {portal === "admin" ? (
              <>
                <ShieldCheck className="w-3.5 h-3.5" /> Admin
              </>
            ) : (
              <>
                <UserCheck className="w-3.5 h-3.5" /> Agent
              </>
            )}
          </span>
        </div>

        <div className="flex rounded-xl bg-slate-100 dark:bg-slate-800 p-1 text-xs font-semibold">
          <Link
            href="/login/admin"
            className={`flex-1 py-2 text-center rounded-lg transition ${
              portal === "admin"
                ? "bg-white dark:bg-slate-900 text-[#2563EB] shadow-sm"
                : "text-slate-500"
            }`}
          >
            Admin
          </Link>
          <Link
            href="/login/agent"
            className={`flex-1 py-2 text-center rounded-lg transition ${
              portal === "agent"
                ? "bg-white dark:bg-slate-900 text-[#2563EB] shadow-sm"
                : "text-slate-500"
            }`}
          >
            Agent
          </Link>
        </div>

        {error && (
          <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/50 border border-red-200 dark:border-red-900 text-xs text-red-700 dark:text-red-300">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold mb-1.5 text-slate-600 dark:text-slate-300">
              Work Email
            </label>
            <div className="relative">
              <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full pl-9 pr-3 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm focus:ring-2 focus:ring-blue-500 outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold mb-1.5 text-slate-600 dark:text-slate-300">
              Password
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full pl-9 pr-3 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm focus:ring-2 focus:ring-blue-500 outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold mb-1.5 text-slate-600 dark:text-slate-300">
              Company Slug (optional)
            </label>
            <input
              type="text"
              placeholder="e.g. apex-health or brightedu"
              value={companySlug}
              onChange={(e) => setCompanySlug(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm focus:ring-2 focus:ring-blue-500 outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={busy}
            className="w-full py-2.5 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-sm font-semibold shadow-sm transition disabled:opacity-60"
          >
            {busy ? "Signing in..." : `Sign in as ${portal === "admin" ? "Admin" : "Agent"}`}
          </button>
        </form>

        <div className="flex items-center justify-between text-xs">
          <Link href="/reset-password" className="text-[#2563EB] hover:underline font-medium">
            Forgot password?
          </Link>
          <span className="text-slate-400">Multi-tenant isolated</span>
        </div>

        <div className="pt-4 border-t border-slate-200 dark:border-slate-800 space-y-2">
          <div className="text-[11px] font-semibold text-slate-500 uppercase">
            Quick Demo Accounts
          </div>
          <div className="flex flex-wrap gap-1.5">
            {presets.map((p) => (
              <button
                key={p.email}
                type="button"
                onClick={() => {
                  setEmail(p.email);
                  setPassword(p.pass);
                }}
                className="px-2.5 py-1 rounded-lg bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 text-xs font-medium hover:bg-blue-100"
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
