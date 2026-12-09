import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, MessageCircle, Search } from "lucide-react";
import { api } from "../api";
import { Avatar, Empty, SkelRows, StatusBadge, timeAgo, useFetch } from "../ui";
import Chat from "../Chat";

type C = { lead: number; name: string; phone: string; owner: string | null; last_body: string; last_at: string; last_dir: string; unread: number; window_open: boolean; status: string };

export default function WhatsApp() {
  const [q, setQ] = useState("");
  const [unread, setUnread] = useState(false);
  const [sel, setSel] = useState<number | null>(null);
  const d = useFetch(() => api<{ results: C[]; configured: boolean }>(`/whatsapp/conversations/?search=${encodeURIComponent(q)}${unread ? "&unread=1" : ""}`), [q, unread]);
  useEffect(() => { const t = setInterval(d.reload, 10000); return () => clearInterval(t); }, [d.reload]);
  const rows = d.data?.results ?? [];
  const cur = rows.find((r) => r.lead === sel) ?? null;
  useEffect(() => { if (sel === null && rows.length && window.innerWidth > 900) setSel(rows[0].lead); }, [rows.length]);

  return (
    <>
      <div className="page-head"><div><h1>WhatsApp inbox</h1><p>One company number, your whole team. Every message shows who sent it.</p></div></div>
      {d.data && !d.data.configured && <div className="card card-pad" style={{ marginBottom: 16, borderColor: "var(--warn)" }}>WhatsApp isn't connected yet. Add your Meta WhatsApp Cloud API keys under <Link to="/settings">Automation &amp; setup</Link>.</div>}
      <div className="inbox card">
        <div className={`inbox-list ${cur ? "hide-mobile" : ""}`}>
          <div style={{ padding: 12, display: "grid", gap: 10, borderBottom: "1px solid var(--border)" }}>
            <form className="search" onSubmit={(e) => e.preventDefault()}><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search conversations" aria-label="Search conversations" /></form>
            <div className="chips"><button className={`chip ${!unread ? "on" : ""}`} onClick={() => setUnread(false)}>All</button><button className={`chip ${unread ? "on" : ""}`} onClick={() => setUnread(true)}>Unread</button></div>
          </div>
          {d.loading && !d.data ? <SkelRows n={6} /> : rows.length === 0 ? <Empty icon={<MessageCircle size={24} />} title="No conversations" hint="Messages appear when customers reply to your WhatsApp." /> : rows.map((r) => (
            <button key={r.lead} className={`conv ${sel === r.lead ? "on" : ""}`} onClick={() => setSel(r.lead)}>
              <Avatar name={r.name} />
              <div className="grow" style={{ minWidth: 0 }}>
                <div className="row between"><b className="ellipsis">{r.name}</b><span className="muted small nowrap">{timeAgo(r.last_at)}</span></div>
                <div className="row between"><span className="muted small ellipsis">{r.last_dir === "out" ? "You: " : ""}{r.last_body}</span>{r.unread > 0 && <span className="unread-dot">{r.unread}</span>}</div>
                {r.owner && <span className="muted small">{r.owner}</span>}
              </div>
            </button>
          ))}
        </div>
        <div className={`inbox-chat ${cur ? "" : "hide-mobile"}`}>
          {cur ? (
            <>
              <div className="row between" style={{ padding: "12px 16px", borderBottom: "1px solid var(--border)" }}>
                <div className="row"><button className="btn ghost sm show-mobile" onClick={() => setSel(null)}>←</button><Avatar name={cur.name} /><div><b>{cur.name}</b><div className="row small"><StatusBadge status={cur.status} />{cur.window_open ? <span className="tag" style={{ color: "var(--ok)" }}>Replying open</span> : <span className="tag">Template only</span>}</div></div></div>
                <Link className="btn secondary sm" to={`/leads/${cur.lead}`}><ExternalLink size={14} /> Open lead</Link>
              </div>
              <div style={{ padding: 12 }}><Chat key={cur.lead} leadId={cur.lead} height={430} onSent={d.reload} /></div>
            </>
          ) : <Empty icon={<MessageCircle size={24} />} title="Select a conversation" />}
        </div>
      </div>
    </>
  );
}
