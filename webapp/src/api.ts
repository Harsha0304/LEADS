// Access token lives in memory only (not readable after tab close, not exposed to localStorage XSS theft).
// Refresh token is kept in sessionStorage so a page reload doesn't force re-login within the tab.
let access: string | null = null;
const BASE = import.meta.env.VITE_API_URL ?? "";

export type User = { id: number; email: string; name: string; role: "admin" | "manager" | "agent"; is_active: boolean; phone?: string; track_location?: boolean; permissions: string[] };
export const can = (u: User | null | undefined, perm: string) => !!u?.permissions?.includes(perm);

export const STATUSES: Record<string, string> = {
  new: "New", contacted: "Contacted", interested: "Interested", site_visit: "Site visit scheduled",
  negotiation: "Negotiation", won: "Won", lost: "Lost", unreachable: "Unreachable",
};

/** Turn whatever the server sent back into one readable sentence (never "null" or a raw JSON blob). */
function errText(data: any): string {
  const flat = (v: any): string => (Array.isArray(v) ? v.map(flat).join(" ") : v && typeof v === "object" ? Object.values(v).map(flat).join(" ") : String(v ?? ""));
  if (typeof data === "string") return data;
  if (data?.detail) return flat(data.detail);
  if (data && typeof data === "object") {
    const parts = Object.entries(data).map(([k, v]) => `${k.replace(/_/g, " ")}: ${flat(v)}`);
    if (parts.length) return parts.join(" · ");
  }
  return "Something went wrong on the server. Please try again.";
}

export class ApiError extends Error {
  constructor(public status: number, public data: any) {
    super(errText(data));
  }
}

let onLogout: () => void = () => {};
export const setLogoutHandler = (fn: () => void) => (onLogout = fn);

async function refresh(): Promise<boolean> {
  const r = sessionStorage.getItem("refresh");
  if (!r) return false;
  const res = await fetch(`${BASE}/api/auth/refresh/`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh: r }),
  });
  if (!res.ok) return false;
  const d = await res.json();
  access = d.access;
  if (d.refresh) sessionStorage.setItem("refresh", d.refresh);
  return true;
}

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown } = {}, retry = true): Promise<T> {
  const res = await fetch(`${BASE}/api${path}`, {
    method: opts.method ?? "GET",
    headers: { "Content-Type": "application/json", ...(access ? { Authorization: `Bearer ${access}` } : {}) },
    body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
  });
  if (res.status === 401 && retry && (await refresh())) return api(path, opts, false);
  if (res.status === 401) { onLogout(); throw new ApiError(401, "Session expired"); }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data);
  return data as T;
}

/** POST a file (multipart form) to an authenticated endpoint. */
export async function upload<T = any>(path: string, form: FormData, retry = true): Promise<T> {
  const res = await fetch(`${BASE}/api${path}`, { method: "POST", headers: access ? { Authorization: `Bearer ${access}` } : {}, body: form });
  if (res.status === 401 && retry && (await refresh())) return upload(path, form, false);
  if (res.status === 401) { onLogout(); throw new ApiError(401, "Session expired"); }
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data);
  return data as T;
}

/** Endpoints customers use without signing in (the public enquiry form). */
export async function publicApi<T = any>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${BASE}/api/public${path}`, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, res.status === 429 ? "Too many tries. Please wait a minute and try again." : data);
  return data as T;
}

/** Download a file from an authenticated endpoint (token is in memory, so a plain link would not work). */
export async function download(path: string, filename: string) {
  const res = await fetch(`${BASE}/api${path}`, { headers: access ? { Authorization: `Bearer ${access}` } : {} });
  if (!res.ok) throw new ApiError(res.status, "Export failed");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a"); a.href = url; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function login(email: string, password: string): Promise<User> {
  const res = await fetch(`${BASE}/api/auth/login/`, {
    method: "POST", headers: { "Content-Type": "application/json", "X-Client": "web" }, body: JSON.stringify({ email, password }),
  });
  const d = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, res.status === 429 ? "Too many attempts. Try again later." : res.status === 403 && d?.detail?.includes("not allowed") ? d.detail : res.status === 403 ? "Invalid credentials, or too many attempts. Try again later." : d);
  access = d.access;
  sessionStorage.setItem("refresh", d.refresh);
  return d.user;
}

export async function restore(): Promise<User | null> {
  if (!(await refresh())) return null;
  return api<User>("/auth/me/");
}

export function logout() {
  access = null;
  sessionStorage.removeItem("refresh");
}
