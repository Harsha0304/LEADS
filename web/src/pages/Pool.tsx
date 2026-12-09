import { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { Flame, Hand, MapPin, Wallet } from "lucide-react";
import { api, can, User } from "../api";
import { Empty, SkelRows, SourceTag, fmtDateTime, timeAgo, useFetch, useToast } from "../ui";

type L = { id: number; name: string; phone: string; city: string; interest: string; budget: string; campaign: string; source_name: string | null; created_at: string };

/** Unclaimed leads. First agent to press Claim owns the lead (atomic on the server). */
export default function Pool({ user }: { user: User }) {
  const toast = useToast();
  const nav = useNavigate();
  const d = useFetch(() => api<{ results: L[]; count: number }>("/leads/?pool=1&page_size=50&ordering=-created_at"), []);
  useEffect(() => { const t = setInterval(d.reload, 10000); return () => clearInterval(t); }, [d.reload]);
  const isAgent = can(user, "leads.claim");

  async function claim(l: L) {
    try { await api(`/leads/${l.id}/claim/`, { method: "POST" }); toast(`${l.name || "Lead"} is yours. Contact them now!`); nav(`/leads/${l.id}`); }
    catch (e: any) { toast(e.message, "err"); d.reload(); }
  }

  const rows = d.data?.results ?? [];
  return (
    <>
      <div className="page-head"><div><h1>New leads</h1><p>{d.loading && !d.data ? "Loading…" : `${rows.length} waiting to be claimed. The fastest response wins the customer.`}</p></div></div>
      {d.loading && !d.data ? <div className="card"><SkelRows n={4} /></div> : rows.length === 0 ? (
        <div className="card"><Empty icon={<Flame size={24} />} title="No unclaimed leads" hint="New leads from Meta, Google and your website appear here the moment they arrive." /></div>
      ) : (
        <div className="pool-grid">
          {rows.map((l) => (
            <div className="card card-pad pool-card" key={l.id}>
              <div className="row between"><span className="pill-new"><Flame size={13} /> New · {timeAgo(l.created_at)}</span><SourceTag name={l.source_name} /></div>
              <h3 style={{ marginTop: 10 }}>{l.name || "(no name)"}</h3>
              <div className="t2 small" style={{ display: "grid", gap: 4, margin: "8px 0 14px" }}>
                {l.interest && <span>{l.interest}</span>}
                {l.city && <span><MapPin size={13} style={{ verticalAlign: -2 }} /> {l.city}</span>}
                {l.budget && <span><Wallet size={13} style={{ verticalAlign: -2 }} /> {l.budget}</span>}
                {l.campaign && <span className="muted">{l.campaign}</span>}
                <span className="muted">{fmtDateTime(l.created_at)}</span>
              </div>
              {isAgent ? <button className="btn" style={{ width: "100%" }} onClick={() => claim(l)}><Hand size={16} /> Claim this lead</button>
                : <button className="btn secondary" style={{ width: "100%" }} onClick={() => nav(`/leads/${l.id}`)}>Open &amp; assign</button>}
            </div>
          ))}
        </div>
      )}
    </>
  );
}
