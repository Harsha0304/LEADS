import { ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, BellRing, CheckCheck, Flame, MessageCircle, Timer, UserCheck, Zap } from "lucide-react";
import { api } from "./api";
import { timeAgo, useToast } from "./ui";

type N = { id: number; kind: string; title: string; body: string; lead: number | null; is_read: boolean; claimable: boolean; created_at: string };

const ICON: Record<string, ReactNode> = {
  new_lead: <Flame size={16} />, claimed: <UserCheck size={16} />, message: <MessageCircle size={16} />,
  sla: <Timer size={16} />, followup: <BellRing size={16} />, stale: <Zap size={16} />, system: <Bell size={16} />,
};

function beep() {
  try {
    const ctx = new AudioContext(); const o = ctx.createOscillator(); const g = ctx.createGain();
    o.type = "sine"; o.frequency.value = 880; g.gain.setValueAtTime(0.0001, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.2, ctx.currentTime + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.5);
    o.connect(g); g.connect(ctx.destination); o.start(); o.stop(ctx.currentTime + 0.5);
  } catch { /* audio blocked until user interacts */ }
}

export default function Bell_({ isAgent }: { isAgent: boolean }) {
  const nav = useNavigate();
  const toast = useToast();
  const [items, setItems] = useState<N[]>([]);
  const [unread, setUnread] = useState(0);
  const [open, setOpen] = useState(false);
  const [ringing, setRinging] = useState(false);
  const seen = useRef<number | null>(null);
  const box = useRef<HTMLDivElement>(null);

  const poll = useCallback(() => {
    api<{ unread: number; results: N[] }>("/notifications/").then((d) => {
      setItems(d.results); setUnread(d.unread);
      const top = d.results.reduce((m, n) => Math.max(m, n.id), 0);
      if (seen.current !== null) {
        const fresh = d.results.filter((n) => n.id > seen.current! && !n.is_read);
        if (fresh.length) {
          beep(); setRinging(true); setTimeout(() => setRinging(false), 1200);
          fresh.slice(0, 3).forEach((n) => {
            toast(n.title);
            if ("Notification" in window && Notification.permission === "granted" && document.hidden) new Notification(n.title, { body: n.body });
          });
        }
      }
      seen.current = Math.max(seen.current ?? 0, top);
    }).catch(() => {});
  }, [toast]);

  useEffect(() => {
    poll();
    const t = setInterval(poll, 15000);
    return () => clearInterval(t);
  }, [poll]);
  useEffect(() => {
    const h = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);

  const toggle = () => {
    setOpen((o) => !o);
    if ("Notification" in window && Notification.permission === "default") Notification.requestPermission();
  };
  const readAll = () => api("/notifications/read/", { method: "POST", body: {} }).then(poll);
  const go = (n: N) => {
    api("/notifications/read/", { method: "POST", body: { ids: [n.id] } }).then(poll);
    setOpen(false);
    if (n.lead) nav(`/leads/${n.lead}`);
  };
  const claim = async (n: N) => {
    try { await api(`/leads/${n.lead}/claim/`, { method: "POST" }); toast("Lead is yours. Contact them now!"); poll(); nav(`/leads/${n.lead}`); setOpen(false); }
    catch (e: any) { toast(e.message, "err"); poll(); }
  };

  return (
    <div className="bell-wrap" ref={box}>
      <button className={`btn secondary icon bell ${ringing ? "ringing" : ""}`} onClick={toggle} aria-label={`Notifications, ${unread} unread`} title="Notifications">
        <Bell size={17} />{unread > 0 && <span className="bell-dot">{unread > 9 ? "9+" : unread}</span>}
      </button>
      {open && (
        <div className="bell-pop" role="dialog" aria-label="Notifications">
          <div className="row between bell-head"><b>Notifications</b><button className="btn ghost sm" onClick={readAll}><CheckCheck size={14} /> Mark all read</button></div>
          <div className="bell-list">
            {items.length === 0 && <div className="muted small" style={{ padding: 24, textAlign: "center" }}>You're all caught up.</div>}
            {items.map((n) => (
              <div key={n.id} className={`bell-item ${n.is_read ? "" : "unread"}`}>
                <span className={`bell-ic k-${n.kind}`}>{ICON[n.kind] ?? <Bell size={16} />}</span>
                <div className="grow" onClick={() => go(n)} role="link" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && go(n)}>
                  <div className="bell-title">{n.title}</div>
                  {n.body && <div className="muted small">{n.body}</div>}
                  <div className="muted small">{timeAgo(n.created_at)}</div>
                </div>
                {isAgent && n.claimable && <button className="btn sm" onClick={() => claim(n)}>Claim</button>}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
