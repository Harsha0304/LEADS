import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { CheckCircle2, AlertTriangle, X, Inbox } from "lucide-react";
import { STATUSES } from "./api";

/* ── formatting ── */
export const timeAgo = (iso: string) => {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 86400 * 7) return `${Math.floor(s / 86400)}d ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
};
export const fmtDateTime = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
export const fmtDuration = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
export const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join("").toUpperCase() || "?";
export const isOverdue = (iso: string | null) => !!iso && new Date(iso).getTime() < Date.now();

const COLORS = ["#3156d3", "#0e8a8a", "#6d4bd1", "#c2562f", "#138a5b", "#b0316b", "#8a6a12", "#2a7bb5"];
const hue = (s: string) => COLORS[[...s].reduce((a, c) => a + c.charCodeAt(0), 0) % COLORS.length];

/** Smoothly counts a number up from 0 (respects reduced-motion). */
export function useCountUp(target: number, ms = 900) {
  const [v, setV] = useState(0);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { setV(target); return; }
    let raf = 0; const t0 = performance.now();
    const step = (t: number) => {
      const p = Math.min(1, (t - t0) / ms);
      setV(Math.round(target * (1 - Math.pow(1 - p, 3))));
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return v;
}

export function Num({ v, dec = 0, suffix = "" }: { v: number; dec?: number; suffix?: string }) {
  const n = useCountUp(Math.round(v * 10 ** dec));
  return <>{(n / 10 ** dec).toLocaleString("en-IN", { minimumFractionDigits: dec, maximumFractionDigits: dec })}{suffix}</>;
}

export function Avatar({ name, size }: { name: string; size?: "sm" | "lg" }) {
  return <span className={`avatar ${size ?? ""}`} style={{ background: hue(name || "?") }} aria-hidden>{initials(name)}</span>;
}

export function StatusBadge({ status }: { status: string }) {
  return <span className={`badge-st st-${status}`}>{STATUSES[status] ?? status}</span>;
}

export function SourceTag({ name }: { name: string | null }) {
  if (!name) return <span className="muted">—</span>;
  const k = name.toLowerCase().includes("meta") ? "src-meta" : name.toLowerCase().includes("google") ? "src-google" : "src-website";
  return <span className="tag"><span className={k}>●</span> {name}</span>;
}

export function Empty({ icon, title, hint, action }: { icon?: ReactNode; title: string; hint?: string; action?: ReactNode }) {
  return (
    <div className="empty">
      <div className="ei">{icon ?? <Inbox size={24} />}</div>
      <b>{title}</b>{hint && <div>{hint}</div>}{action && <div style={{ marginTop: 14 }}>{action}</div>}
    </div>
  );
}

export const Skel = ({ h = 16, w = "100%" }: { h?: number; w?: number | string }) => <div className="skel" style={{ height: h, width: w }} />;
export function SkelRows({ n = 6 }: { n?: number }) {
  return <div style={{ padding: 20, display: "grid", gap: 14 }}>{Array.from({ length: n }, (_, i) => <Skel key={i} h={18} />)}</div>;
}

/* ── toasts ── */
type T = { id: number; msg: string; kind: "ok" | "err" };
const ToastCtx = createContext<(msg: string, kind?: "ok" | "err") => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [list, setList] = useState<T[]>([]);
  const push = useCallback((msg: string, kind: "ok" | "err" = "ok") => {
    const id = Date.now() + Math.random();
    setList((l) => [...l, { id, msg, kind }]);
    setTimeout(() => setList((l) => l.filter((t) => t.id !== id)), 4000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {list.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`}>{t.kind === "ok" ? <CheckCircle2 size={18} /> : <AlertTriangle size={18} />}<span>{t.msg}</span></div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

/* ── modal ── */
export function Modal({ title, onClose, children, footer }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head"><h2>{title}</h2><button className="btn ghost icon" onClick={onClose} aria-label="Close"><X size={18} /></button></div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

/* ── data hook ── */
export function useFetch<T>(loader: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const reload = useCallback(() => {
    setLoading(true);
    return loader().then((d) => { setData(d); setError(""); }).catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, deps);
  useEffect(() => { reload(); }, [reload]);
  return { data, setData, loading, error, reload };
}
