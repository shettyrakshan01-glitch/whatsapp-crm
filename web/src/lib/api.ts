export const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "/api/v1";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  phone?: string;
  role: "SUPER_ADMIN" | "ADMIN" | "MANAGER" | "AGENT";
  company_id: string | null;
  company_name: string | null;
  company_slug: string | null;
  calling_mode: "VIRTUAL" | "SIM";
  can_bulk_upload: boolean;
  agent_presence: "AVAILABLE" | "ON_CALL" | "ON_BREAK" | "OFFLINE";
  enabled_modules: Record<string, boolean>;
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("pd_access_token");
}

export function setStoredTokens(access: string, refresh: string) {
  localStorage.setItem("pd_access_token", access);
  localStorage.setItem("pd_refresh_token", refresh);
}

export function clearStoredTokens() {
  localStorage.removeItem("pd_access_token");
  localStorage.removeItem("pd_refresh_token");
  localStorage.removeItem("pd_cached_user");
}

export async function apiFetch<T = any>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let res = await fetch(`${API_BASE}${path}`, { ...options, headers });

  if (res.status === 401 && typeof window !== "undefined") {
    const refresh = localStorage.getItem("pd_refresh_token");
    if (refresh) {
      try {
        const rRes = await fetch(`${API_BASE}/auth/refresh`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: refresh }),
        });
        if (rRes.ok) {
          const data = await rRes.json();
          setStoredTokens(data.access_token, data.refresh_token);
          headers.set("Authorization", `Bearer ${data.access_token}`);
          res = await fetch(`${API_BASE}${path}`, { ...options, headers });
          if (res.status === 401) {
            clearStoredTokens();
            if (typeof window !== "undefined") {
              window.dispatchEvent(new CustomEvent("pulsedesk:auth-expired"));
            }
          }
        } else if (rRes.status === 401 || rRes.status === 403) {
          clearStoredTokens();
          if (typeof window !== "undefined") {
            window.dispatchEvent(new CustomEvent("pulsedesk:auth-expired"));
          }
        }
      } catch {
        // Do not wipe tokens on transient mobile network drop during SIM dialer return
      }
    } else if (!path.startsWith("/auth/")) {
      clearStoredTokens();
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("pulsedesk:auth-expired"));
      }
    }
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      detail = err.detail || detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }

  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    return res.json();
  }
  return res as unknown as T;
}

export async function downloadWithAuth(path: string, filename: string) {
  const token = getStoredToken();
  const res = await fetch(`${API_BASE}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error("Download failed");
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
