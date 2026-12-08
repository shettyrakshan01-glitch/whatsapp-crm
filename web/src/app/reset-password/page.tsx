"use client";

import React, { useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";

export default function ResetPasswordPage() {
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [step, setStep] = useState<"req" | "confirm" | "done">("req");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const requestReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      const res = await apiFetch("/auth/password-reset/request", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      if (res.dev_reset_token) {
        setToken(res.dev_reset_token);
        setMsg("Development mode: reset token pre-filled below.");
      } else {
        setMsg(res.message);
      }
      setStep("confirm");
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const confirmReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await apiFetch("/auth/password-reset/confirm", {
        method: "POST",
        body: JSON.stringify({ token, new_password: newPassword }),
      });
      setStep("done");
    } catch (e: any) {
      setErr(e.message);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-[#EFF6FF] dark:bg-slate-950 p-4">
      <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl shadow-xl border border-slate-200 dark:border-slate-800 p-8 space-y-4">
        <h1 className="text-lg font-bold">Reset Password</h1>
        {err && <div className="p-3 rounded-xl bg-red-50 text-red-700 text-xs">{err}</div>}
        {msg && <div className="p-3 rounded-xl bg-blue-50 text-blue-700 text-xs">{msg}</div>}

        {step === "req" && (
          <form onSubmit={requestReset} className="space-y-4">
            <input
              type="email"
              required
              placeholder="Enter your work email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-3 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
            />
            <button className="w-full py-2.5 rounded-xl bg-[#2563EB] text-white text-sm font-semibold">
              Send Reset Token
            </button>
          </form>
        )}

        {step === "confirm" && (
          <form onSubmit={confirmReset} className="space-y-3">
            <input
              type="text"
              required
              placeholder="Reset Token"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
            />
            <input
              type="password"
              required
              minLength={8}
              placeholder="New Password (min 8 chars)"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-sm"
            />
            <button className="w-full py-2.5 rounded-xl bg-[#2563EB] text-white text-sm font-semibold">
              Update Password
            </button>
          </form>
        )}

        {step === "done" && (
          <div className="space-y-3">
            <p className="text-sm text-emerald-700">Password updated successfully.</p>
            <Link
              href="/login/admin"
              className="block w-full text-center py-2.5 rounded-xl bg-[#2563EB] text-white text-sm font-semibold"
            >
              Return to Login
            </Link>
          </div>
        )}

        <Link href="/login/admin" className="block text-xs text-[#2563EB] hover:underline">
          Back to Login
        </Link>
      </div>
    </div>
  );
}
