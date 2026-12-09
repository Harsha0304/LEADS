import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CornerDownLeft, Moon, LogOut, Search, User as UserIcon, ArrowRight } from "lucide-react";
import { api } from "./api";

export type Cmd = { id: string; label: string; hint?: string; group: string; run: () => void; icon?: React.ReactNode };

/** Ctrl/⌘+K: jump anywhere, find a lead, or run an action without touching the mouse. */
export default function CommandPalette({ open, onClose, commands }: { open: boolean; onClose: () => void; commands: Cmd[] }) {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);
  const [leads, setLeads] = useState<{ id: number; name: string; city: string; status: string }[]>([]);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => { if (open) { setQ(""); setIdx(0); setLeads([]); setTimeout(() => input.current?.focus(), 30); } }, [open]);
  useEffect(() => {
    if (!open || q.trim().length < 2) { setLeads([]); return; }
    const t = setTimeout(() => api<{ results: any[] }>(`/leads/?search=${encodeURIComponent(q)}&page_size=5`).then((d) => setLeads(d.results)).catch(() => {}), 200);
    return () => clearTimeout(t);
  }, [q, open]);

  const items: Cmd[] = useMemo(() => {
    const s = q.trim().toLowerCase();
    const base = commands.filter((c) => !s || c.label.toLowerCase().includes(s));
    const found: Cmd[] = leads.map((l) => ({ id: `l${l.id}`, label: l.name || "(no name)", hint: [l.city, l.status].filter(Boolean).join(" · "), group: "Leads", icon: <UserIcon size={16} />, run: () => nav(`/leads/${l.id}`) }));
    return [...found, ...base];
  }, [q, commands, leads, nav]);

  useEffect(() => setIdx(0), [q]);
  if (!open) return null;
  const go = (c?: Cmd) => { if (c) { onClose(); c.run(); } };
  const key = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(items.length - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(0, i - 1)); }
    else if (e.key === "Enter") go(items[idx]);
    else if (e.key === "Escape") onClose();
  };
  let last = "";
  return (
    <div className="cmdk-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="cmdk" role="dialog" aria-label="Command palette" onKeyDown={key}>
        <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search leads, jump to a page, run an action…" aria-label="Command" />
        <div className="cmdk-list">
          {items.length === 0 && <div className="muted" style={{ padding: 24, textAlign: "center" }}>Nothing found</div>}
          {items.map((c, i) => {
            const head = c.group !== last ? <div className="cmdk-group">{c.group}</div> : null;
            last = c.group;
            return (
              <div key={c.id}>{head}
                <button className={`cmdk-item ${i === idx ? "on" : ""}`} onMouseEnter={() => setIdx(i)} onClick={() => go(c)}>
                  {c.icon ?? <ArrowRight size={16} />}<span>{c.label}</span>{c.hint && <small>{c.hint}</small>}
                  {i === idx && <CornerDownLeft size={14} style={{ marginLeft: c.hint ? 8 : "auto" }} />}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
export const ActionIcons = { Moon, LogOut, Search };
