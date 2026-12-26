import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Flame, MapPin, UserPlus, Wallet } from "lucide-react";
import { api } from "../api";
import { Empty, SkelRows, SourceTag, fmtDateTime, timeAgo, useFetch, useToast } from "../ui";

type L = { id: number; name: string; phone: string; city: string; interest: string; budget: string; campaign: string; source_name: string | null; created_at: string };
type Agent = { id: number; name: string };

/** Leads nobody owns yet. An admin or manager gives each one to an agent from here. */
export default function Pool({ onAssigned }: { onAssigned: () => void }) {
  const toast = useToast();
  const d = useFetch(() => api<{ results: L[]; count: number }>("/leads/?pool=1&page_size=50&ordering=-created_at"), []);
  const agents = useFetch(() => api<Agent[]>("/auth/agents/"), []);
  const [pick, setPick] = useState<Record<number, string>>({}); // lead id -> chosen agent id
  const [saving, setSaving] = useState<number | null>(null);
  useEffect(() => { const t = setInterval(d.reload, 10000); return () => clearInterval(t); }, [d.reload]);

  async function assign(l: L) {
    const agent = agents.data?.find((a) => String(a.id) === pick[l.id]);
    if (!agent) return;
    setSaving(l.id);
    try { await api(`/leads/${l.id}/assign/`, { method: "POST", body: { agent: agent.id } }); toast(`${l.name || "Lead"} assigned to ${agent.name}`); onAssigned(); }
    catch (e: any) { toast(e.message, "err"); }
    setSaving(null);
    d.reload();
  }

  const rows = d.data?.results ?? [];
  const total = d.data?.count ?? 0;
  const noAgents = agents.data?.length === 0;
  return (
    <>
      <div className="page-head"><div><h1>New leads</h1><p>{d.loading && !d.data ? "Loading…" : `${total} waiting to be assigned.${total > rows.length ? ` Showing the newest ${rows.length}.` : ""} The fastest response wins the customer.`}</p></div></div>
      {d.loading && !d.data ? <div className="card"><SkelRows n={4} /></div> : rows.length === 0 ? (
        <div className="card"><Empty icon={<Flame size={24} />} title="No leads waiting" hint="New leads from Meta, Google and your website appear here the moment they arrive." /></div>
      ) : (
        <div className="pool-grid">
          {rows.map((l) => (
            <div className="card card-pad pool-card" key={l.id}>
              <div className="row between"><span className="pill-new"><Flame size={13} /> New · {timeAgo(l.created_at)}</span><SourceTag name={l.source_name} /></div>
              <h3 style={{ marginTop: 10 }}><Link to={`/leads/${l.id}`}>{l.name || "(no name)"}</Link></h3>
              <div className="t2 small" style={{ display: "grid", gap: 4, margin: "8px 0 14px" }}>
                {l.interest && <span>{l.interest}</span>}
                {l.city && <span><MapPin size={13} style={{ verticalAlign: -2 }} /> {l.city}</span>}
                {l.budget && <span><Wallet size={13} style={{ verticalAlign: -2 }} /> {l.budget}</span>}
                {l.campaign && <span className="muted">{l.campaign}</span>}
                <span className="muted">{fmtDateTime(l.created_at)}</span>
              </div>
              <div className="row">
                <select className="grow" style={{ minWidth: 0 }} value={pick[l.id] ?? ""} disabled={noAgents || saving === l.id} aria-label={`Assign ${l.name || "this lead"} to`}
                  onChange={(e) => setPick((p) => ({ ...p, [l.id]: e.target.value }))}>
                  <option value="">{noAgents ? "No active agents" : "Assign to…"}</option>
                  {(agents.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                </select>
                <button className="btn" disabled={!pick[l.id] || saving === l.id} onClick={() => assign(l)}><UserPlus size={16} /> {saving === l.id ? "Assigning…" : "Assign"}</button>
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
