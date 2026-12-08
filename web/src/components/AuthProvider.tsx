"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  AuthUser,
  apiFetch,
  clearStoredTokens,
  getStoredToken,
  setStoredTokens,
} from "@/lib/api";

interface SidebarCounts {
  leads: number;
  followups: number;
  inbox_unread: number;
}

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  darkMode: boolean;
  toggleDarkMode: () => void;
  sidebarCounts: SidebarCounts;
  refreshCounts: () => Promise<void>;
  refreshUser: () => Promise<void>;
  loginWithPortal: (
    portal: "admin" | "agent",
    email: string,
    password: string,
    companySlug?: string
  ) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const PUBLIC_PATHS = ["/login/admin", "/login/agent", "/reset-password", "/download-app"];

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [darkMode, setDarkMode] = useState(false);
  const [sidebarCounts, setSidebarCounts] = useState<SidebarCounts>({
    leads: 0,
    followups: 0,
    inbox_unread: 0,
  });

  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    const saved = localStorage.getItem("pd_dark_mode") === "true";
    setDarkMode(saved);
    document.documentElement.classList.toggle("dark", saved);
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    const onAuthExpired = () => {
      setUser(null);
    };
    window.addEventListener("pulsedesk:auth-expired", onAuthExpired);
    return () => {
      window.removeEventListener("pulsedesk:auth-expired", onAuthExpired);
    };
  }, []);

  const toggleDarkMode = () => {
    const next = !darkMode;
    setDarkMode(next);
    localStorage.setItem("pd_dark_mode", String(next));
    document.documentElement.classList.toggle("dark", next);
  };

  const refreshCounts = useCallback(async () => {
    if (!getStoredToken()) return;
    try {
      const summary = await apiFetch("/dashboard/summary");
      if (summary?.sidebar_counts) {
        setSidebarCounts(summary.sidebar_counts);
      }
    } catch {
      // ignore for superadmin or initial load
    }
  }, []);

  const refreshUser = useCallback(async () => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await apiFetch<AuthUser>("/auth/me");
      setUser(me);
      localStorage.setItem("pd_cached_user", JSON.stringify(me));
      await refreshCounts();
    } catch {
      if (!getStoredToken()) {
        setUser(null);
      } else {
        // Keep cached session alive if returning from SIM phone dialer during transient offline moment
        const cached = localStorage.getItem("pd_cached_user");
        if (cached) {
          try {
            setUser(JSON.parse(cached));
          } catch {
            clearStoredTokens();
            setUser(null);
          }
        } else {
          clearStoredTokens();
          setUser(null);
        }
      }
    } finally {
      setLoading(false);
    }
  }, [refreshCounts]);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  useEffect(() => {
    if (!loading && !user && !PUBLIC_PATHS.some((p) => pathname.startsWith(p))) {
      router.replace("/login/admin");
    }
  }, [loading, user, pathname, router]);

  const loginWithPortal = async (
    portal: "admin" | "agent",
    email: string,
    password: string,
    companySlug?: string
  ) => {
    const res = await apiFetch(`/auth/${portal}/login`, {
      method: "POST",
      body: JSON.stringify({
        email,
        password,
        company_slug: companySlug || undefined,
        device_type: "WEB",
      }),
    });
    setStoredTokens(res.access_token, res.refresh_token);
    setUser(res.user);
    localStorage.setItem("pd_cached_user", JSON.stringify(res.user));
    await refreshCounts();
    router.push("/dashboard");
  };

  const logout = async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST" });
    } catch {
      // ignore
    }
    clearStoredTokens();
    setUser(null);
    router.push("/login/admin");
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        darkMode,
        toggleDarkMode,
        sidebarCounts,
        refreshCounts,
        refreshUser,
        loginWithPortal,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
