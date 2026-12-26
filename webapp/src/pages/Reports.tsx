import { useState } from "react";
import { Link } from "react-router-dom";
import { Download, IndianRupee, MessageCircle, Phone, Target, Timer, Trophy, TrendingUp, X } from "lucide-react";
import { api, download, STATUSES } from "../api";
import { Avatar, Empty, Modal, SkelRows, SourceTag, StatusBadge, fmtDateTime, useFetch, useToast } from "../ui";
import { inr, inrShort } from "../components";

type A = { rank: number; id: number; name: string; assigned: number; handled: number; calls: number; whatsapp_sent: number; recordings: number; site_visits: number; wins: number; revenue: number; win_rate: number; avg_response_min: number | null; sla_breaches: number; open_leads: number; overdue_followups: number; incentive: number };
type Team = { agents: A[]; totals: Record<string, number>; daily: { date: string; leads: number; won: number }[] };
type H = { count: number; results: { lead: number; name: string; phone: string; status: string; source: string | null; campaign: string; owner: string | null; received: string; response_min: number | null; handlers: { name: string; actions: number }[]; deal_value: number }[] };
type S = { sources: Src[]; campaigns: Src[] };
type Src = { source: string; campaign: string; leads: number; contacted: number; visits: number; won: number; revenue: number; win_rate: number };
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function Dual({ data }: { data: Team["daily"] }) {
  const max = Math.max(3, ...data.map((d) => d.leads));
  const w = 100 / Math.max(1, data.length);
  return (
    <div>
      <svg viewBox="0 0 600 150" preserveAspectRatio="none" width="100%" height="150" role="img" aria-label="Leads received and won per day">
        {data.map((d, i) => (
          <g key={d.date}>
            <rect x={i * w * 6 + 1} y={140 - (d.leads / max) * 120} width={w * 6 - 3} height={(d.leads / max) * 120} rx="2" fill="var(--brand)" opacity=".35"><title>{`${d.date}: ${d.leads} leads, ${d.won} won`}</title></rect>
            <rect x={i * w * 6 + 1} y={140 - (d.won / max) * 120} width={w * 6 - 3} height={(d.won / max) * 120} rx="2" fill="var(--ok)"><title>{`${d.date}: ${d.won} won`}</title></rect>
          </g>
        ))}
      </svg>
      <div className="legend" style={{ flexDirection: "row", gap: 16, fontSize: 12.5, marginTop: 8 }}><span><i className="dot" style={{ background: "var(--brand)", opacity: .4 }} /> Leads received</span><span><i className="dot" style={{ background: "var(--ok)" }} /> Deals won</span></div>
    </div>
  );
}

function AgentModal({ id, from, to, onClose }: { id: number; from: string; to: string; onClose: () => void }) {
  const d = useFetch(() => api<{ agent: A; team_size: number; leads: { lead: number; name: string; phone: string; status: string; owner: string | null; is_owner: boolean; actions: number; calls: number; whatsapp: number; deal_value: number; response_min: number | null }[]; daily: Team["daily"] }>(`/reports/agent/${id}/?from=${from}&to=${to}`), [id, from, to]);
  const a = d.data?.agent;
  return (
    <Modal title={a ? `${a.name} — performance` : "Loading…"} onClose={onClose}>
      {!a ? <SkelRows n={5} /> : (
        <div style={{ display: "grid", gap: 16, minWidth: 0 }}>
          <div className="grid-kpi">
            <div className="kpi"><div className="lbl">Rank</div><div className="val">#{a.rank} <span className="muted small">of {d.data!.team_size}</span></div></div>
            <div className="kpi"><div className="lbl">Won</div><div className="val">{a.wins}</div></div>
            <div className="kpi"><div className="lbl">Revenue</div><div className="val">{inrShort(a.revenue)}</div></div>
            <div className="kpi"><div className="lbl">Incentive</div><div className="val">{inr(a.incentive)}</div></div>
          </div>
          <Dual data={d.data!.daily} />
          <div className="small t2">Handled {a.handled} leads · {a.calls} calls · {a.whatsapp_sent} WhatsApp · avg first response {a.avg_response_min ?? "—"} min · {a.sla_breaches} SLA breaches</div>
          <div className="table-wrap" style={{ maxHeight: 300, overflow: "auto" }}><table className="tbl">
            <thead><tr><th>Customer</th><th>Status</th><th>Actions</th><th>Role</th></tr></thead>
            <tbody>{d.data!.leads.map((l) => (
              <tr key={l.lead} style={{ cursor: "default" }}><td><Link to={`/leads/${l.lead}`} onClick={onClose}><b>{l.name || l.phone}</b></Link></td><td><StatusBadge status={l.status} /></td>
                <td className="mono">{l.actions} ({l.calls}📞 {l.whatsapp}💬)</td><td>{l.is_owner ? "Owner" : <span className="muted">Helped ({l.owner ?? "—"})</span>}</td></tr>))}</tbody>
          </table></div>
        </div>
      )}
    </Modal>
  );
}

export default function Reports() {
  const toast = useToast();
  const [days, setDays] = useState(30);
  const [tab, setTab] = useState<"team" | "handling" | "sources">("team");
  const [agent, setAgent] = useState<number | null>(null);
  const [hq, setHq] = useState({ search: "", status: "", page: 1 });
  const from = iso(new Date(Date.now() - (days - 1) * 864e5)), to = iso(new Date());
  const team = useFetch(() => api<Team>(`/reports/team/?from=${from}&to=${to}`), [days]);
  const hand = useFetch(() => api<H>(`/reports/handling/?from=${from}&to=${to}&page=${hq.page}&page_size=15&status=${hq.status}&search=${encodeURIComponent(hq.search)}`), [days, hq.page, hq.status, hq.search]);
  const src = useFetch(() => api<S>(`/reports/sources/?from=${from}&to=${to}`), [days]);
  const t = team.data?.totals;
  const exp = (what: "team" | "handling") => download(`/reports/${what}.csv?from=${from}&to=${to}`, `${what}-${from}-${to}.csv`).then(() => toast("Report downloaded")).catch((e) => toast(e.message, "err"));

  return (
    <>
      <div className="page-head">
        <div><h1>Team reports</h1><p>Who handled which customer, how fast, and what it earned.</p></div>
        <div className="row wrap">
          <div className="seg">{[7, 30, 90].map((n) => <button key={n} className={days === n ? "on" : ""} onClick={() => setDays(n)}>{n} days</button>)}</div>
          {tab !== "sources" && <button className="btn secondary" onClick={() => exp(tab)}><Download size={15} /> Export CSV</button>}
        </div>
      </div>

      <div className="grid-kpi" style={{ marginBottom: 18 }}>
        <div className="kpi"><div className="lbl"><Target size={14} /> Leads assigned</div><div className="val">{t?.assigned ?? "—"}</div></div>
        <div className="kpi"><div className="lbl"><Trophy size={14} /> Deals won</div><div className="val">{t?.wins ?? "—"}</div><div className="muted small">{t?.win_rate ?? 0}% conversion</div></div>
        <div className="kpi"><div className="lbl"><IndianRupee size={14} /> Revenue</div><div className="val">{t ? inrShort(t.revenue) : "—"}</div></div>
        <div className="kpi"><div className="lbl"><TrendingUp size={14} /> Incentives payable</div><div className="val">{t ? inr(t.incentive) : "—"}</div></div>
      </div>

      <div className="card">
        <div className="tabs">
          <button className={tab === "team" ? "on" : ""} onClick={() => setTab("team")}>Team performance</button>
          <button className={tab === "handling" ? "on" : ""} onClick={() => setTab("handling")}>Customer handling log</button>
          <button className={tab === "sources" ? "on" : ""} onClick={() => setTab("sources")}>Campaigns &amp; sources</button>
        </div>

        {tab === "team" && (!team.data ? <SkelRows n={6} /> : (
          <>
            <div className="card-pad"><Dual data={team.data.daily} /></div>
            <div className="table-wrap"><table className="tbl">
              <thead><tr><th>#</th><th>Agent</th><th>Assigned</th><th className="hide-sm">Handled</th><th className="hide-sm"><Phone size={12} /> Calls</th><th className="hide-sm"><MessageCircle size={12} /> WA</th><th className="hide-sm">Visits</th><th>Won</th><th>Conv.</th><th className="hide-sm"><Timer size={12} /> Response</th><th className="hide-sm">SLA ✗</th><th>Revenue</th><th>Incentive</th></tr></thead>
              <tbody>{team.data.agents.map((a) => (
                <tr key={a.id} onClick={() => setAgent(a.id)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setAgent(a.id)}>
                  <td className="mono">{a.rank}</td><td><div className="person"><Avatar name={a.name} /><div><b>{a.name}</b><span>{a.open_leads} open · {a.overdue_followups} overdue</span></div></div></td>
                  <td className="mono">{a.assigned}</td><td className="hide-sm mono">{a.handled}</td><td className="hide-sm mono">{a.calls}</td><td className="hide-sm mono">{a.whatsapp_sent}</td><td className="hide-sm mono">{a.site_visits}</td>
                  <td className="mono"><b>{a.wins}</b></td><td className="mono">{a.win_rate}%</td><td className="hide-sm mono">{a.avg_response_min === null ? "—" : `${a.avg_response_min}m`}</td>
                  <td className="hide-sm mono" style={{ color: a.sla_breaches ? "var(--danger)" : undefined }}>{a.sla_breaches}</td><td className="mono">{inrShort(a.revenue)}</td><td className="mono"><b>{inr(a.incentive)}</b></td>
                </tr>))}</tbody>
            </table></div>
            <p className="muted small" style={{ padding: "10px 16px" }}>Click an agent for the full drill-down. Incentive uses the plan configured in Automation &amp; setup.</p>
          </>
        ))}

        {tab === "handling" && (
          <>
            <div className="row wrap" style={{ padding: 14 }}>
              <input placeholder="Search customer, phone, campaign" value={hq.search} onChange={(e) => setHq({ ...hq, search: e.target.value, page: 1 })} style={{ minWidth: 260 }} aria-label="Search" />
              <select value={hq.status} onChange={(e) => setHq({ ...hq, status: e.target.value, page: 1 })} aria-label="Status"><option value="">All statuses</option>{Object.entries(STATUSES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
              {(hq.search || hq.status) && <button className="btn ghost sm" onClick={() => setHq({ search: "", status: "", page: 1 })}><X size={14} /> Clear</button>}
            </div>
            {!hand.data ? <SkelRows n={6} /> : hand.data.results.length === 0 ? <Empty title="No leads in this period" /> : (
              <>
                <div className="table-wrap"><table className="tbl">
                  <thead><tr><th>Customer</th><th>Source</th><th>Owner</th><th>Handled by</th><th>Status</th><th className="hide-sm">First response</th><th>Deal</th></tr></thead>
                  <tbody>{hand.data.results.map((r) => (
                    <tr key={r.lead} style={{ cursor: "default" }}>
                      <td><Link to={`/leads/${r.lead}`}><b>{r.name}</b></Link><div className="muted small">{fmtDateTime(r.received)}</div></td>
                      <td><SourceTag name={r.source} /><div className="muted small">{r.campaign}</div></td>
                      <td>{r.owner ?? <span style={{ color: "var(--warn)" }}>Unassigned</span>}</td>
                      <td className="small">{r.handlers.length ? r.handlers.map((h) => `${h.name} (${h.actions})`).join(", ") : <span className="muted">—</span>}</td>
                      <td><StatusBadge status={r.status} /></td><td className="hide-sm mono">{r.response_min === null ? "—" : `${r.response_min} min`}</td><td className="mono">{r.deal_value ? inrShort(r.deal_value) : "—"}</td>
                    </tr>))}</tbody>
                </table></div>
                <div className="pager"><span>{hand.data.count} leads</span><div className="row"><button className="btn secondary sm" disabled={hq.page <= 1} onClick={() => setHq({ ...hq, page: hq.page - 1 })}>Prev</button><span>{hq.page} / {Math.max(1, Math.ceil(hand.data.count / 15))}</span><button className="btn secondary sm" disabled={hq.page * 15 >= hand.data.count} onClick={() => setHq({ ...hq, page: hq.page + 1 })}>Next</button></div></div>
              </>
            )}
          </>
        )}

        {tab === "sources" && (!src.data ? <SkelRows n={5} /> : (
          <div className="table-wrap"><table className="tbl">
            <thead><tr><th>Source / campaign</th><th>Leads</th><th>Contacted</th><th>Site visits</th><th>Won</th><th>Conv.</th><th>Revenue</th></tr></thead>
            <tbody>{src.data.campaigns.map((c, i) => (
              <tr key={i} style={{ cursor: "default" }}><td><SourceTag name={c.source} /><div className="muted small">{c.campaign}</div></td><td className="mono">{c.leads}</td><td className="mono">{c.contacted}</td><td className="mono">{c.visits}</td><td className="mono"><b>{c.won}</b></td><td className="mono">{c.win_rate}%</td><td className="mono">{inrShort(c.revenue)}</td></tr>))}</tbody>
          </table></div>
        ))}
      </div>
      {agent !== null && <AgentModal id={agent} from={from} to={to} onClose={() => setAgent(null)} />}
    </>
  );
}
