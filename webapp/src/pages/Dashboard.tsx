import { Link } from "react-router-dom";
import { Users, TrendingUp, BellRing, Trophy, PhoneCall, UserX, ArrowUpRight, ArrowDownRight, Minus, Phone, StickyNote, ArrowRightLeft } from "lucide-react";
import { api, can, STATUSES, User } from "../api";
import { AreaChart, Donut, Funnel } from "../charts";
import { Avatar, Empty, Num, Skel, timeAgo, useFetch } from "../ui";

type D = {
  kpis: { total: number; new_today: number; last7: number; prev7: number; won: number; conversion: number; overdue_followups: number; due_today: number; unassigned: number; calls_today: number };
  by_status: Record<string, number>;
  trend: { date: string; count: number }[];
  sources: { name: string; leads: number; won: number }[];
  recent: { id: number; kind: string; body: string; user: string; lead_id: number; lead_name: string; at: string }[];
  agents?: { id: number; name: string; open: number; won: number; overdue: number; calls7: number }[];
};

const SRC_COLORS = ["#1877f2", "#ea4335", "#0e8a8a", "#6d4bd1", "#c9a24a"];
const FUNNEL = [["new", "New", "#5b8def"], ["contacted", "Contacted", "#7c6bd6"], ["interested", "Interested", "#2bb0a6"], ["site_visit", "Site visit", "#e29a3f"], ["negotiation", "Negotiation", "#d8b13a"], ["won", "Won", "#2fa56f"]] as const;

function Delta({ cur, prev }: { cur: number; prev: number }) {
  if (!prev && !cur) return <span className="delta flat"><Minus size={12} /> 0%</span>;
  const pct = prev ? Math.round(((cur - prev) / prev) * 100) : 100;
  if (pct === 0) return <span className="delta flat"><Minus size={12} /> 0%</span>;
  return pct > 0 ? <span className="delta up"><ArrowUpRight size={12} />{pct}%</span> : <span className="delta down"><ArrowDownRight size={12} />{Math.abs(pct)}%</span>;
}

export default function Dashboard({ user }: { user: User }) {
  const { data: d, loading, error } = useFetch(() => api<D>("/dashboard/"), []);
  const mgr = can(user, "leads.view_all");
  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";

  if (error) return <Empty title="Couldn't load the dashboard" hint={error} />;
  if (loading || !d) return (
    <>
      <div className="page-head"><div><Skel h={26} w={260} /></div></div>
      <div className="grid-kpi">{[0, 1, 2, 3].map((i) => <div key={i} className="card kpi"><Skel h={14} w={110} /><Skel h={30} w={80} /></div>)}</div>
      <div className="card card-pad"><Skel h={190} /></div>
    </>
  );

  const k = d.kpis;
  const sources = d.sources.map((s, i) => ({ name: s.name, value: s.leads, color: SRC_COLORS[i % SRC_COLORS.length] }));
  const rows = FUNNEL.map(([key, label, color]) => ({ label, value: d.by_status[key] ?? 0, color }));
  const icon = (kind: string) => kind === "call" ? <Phone size={14} /> : kind === "status" ? <ArrowRightLeft size={14} /> : <StickyNote size={14} />;

  return (
    <>
      <div className="page-head">
        <div><h1>{greet}, {user.name.split(" ")[0]} 👋</h1><p>{mgr ? "Here's how your sales pipeline is performing." : "Here's what needs your attention today."}</p></div>
        <Link to="/leads?view=board" className="btn gold">Open pipeline</Link>
      </div>

      <div className="grid-kpi">
        <Link to="/leads" className="card kpi"><div className="label"><span className="ico"><Users size={16} /></span>New leads (7 days)</div><div className="val mono"><Num v={k.last7} /></div><div className="sub"><Delta cur={k.last7} prev={k.prev7} /> vs previous 7 days · {k.new_today} today</div></Link>
        <Link to="/followups" className={`card kpi ${k.overdue_followups ? "warn" : ""}`}><div className="label"><span className="ico"><BellRing size={16} /></span>Overdue follow-ups</div><div className="val mono"><Num v={k.overdue_followups} /></div><div className="sub">{k.due_today} more due later today</div></Link>
        <Link to="/leads?status=won" className="card kpi ok"><div className="label"><span className="ico"><Trophy size={16} /></span>Conversion rate</div><div className="val mono"><Num v={k.conversion} dec={1} suffix="%" /></div><div className="sub">{k.won} won of {k.total} leads</div></Link>
        {mgr && k.unassigned > 0
          ? <Link to="/leads?assigned_to=none" className="card kpi warn"><div className="label"><span className="ico"><UserX size={16} /></span>Unassigned leads</div><div className="val mono"><Num v={k.unassigned} /></div><div className="sub">Assign these to an agent</div></Link>
          : <div className="card kpi violet"><div className="label"><span className="ico"><PhoneCall size={16} /></span>Calls logged today</div><div className="val mono"><Num v={k.calls_today} /></div><div className="sub">across {mgr ? "the team" : "your leads"}</div></div>}
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-head"><h3>Lead flow</h3><span className="muted small">Last 14 days</span></div>
          <div className="card-pad"><AreaChart data={d.trend} /></div>
        </div>
        <div className="card">
          <div className="card-head"><h3>Lead sources</h3><span className="muted small">{mgr ? "All leads" : "Your leads"}</span></div>
          <div className="card-pad">{sources.length ? <Donut items={sources} centre={String(k.total)} /> : <Empty title="No leads yet" />}</div>
        </div>
      </div>

      <div className="grid-2e">
        <div className="card">
          <div className="card-head"><h3>Pipeline funnel</h3><Link to="/leads?view=board" className="small">View board →</Link></div>
          <div className="card-pad"><Funnel rows={rows} /></div>
        </div>
        <div className="card">
          <div className="card-head"><h3>Recent activity</h3></div>
          <div style={{ marginTop: 8 }}>
            {d.recent.length === 0 && <Empty title="No activity yet" hint="Calls and notes will show here." />}
            {d.recent.map((a) => (
              <div className="act-row" key={a.id}>
                <Avatar name={a.user} size="sm" />
                <div className="grow"><div><b>{a.user}</b> <span className="muted">{icon(a.kind)}</span> <Link to={`/leads/${a.lead_id}`}>{a.lead_name}</Link></div>
                  {a.body && <div className="t2 small" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{a.body}</div>}</div>
                <span className="muted small nowrap">{timeAgo(a.at)}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {mgr && d.agents && (
        <div className="card">
          <div className="card-head" style={{ paddingBottom: 12 }}><h3>Team performance</h3><span className="muted small">Calls = last 7 days</span></div>
          <div className="lb-row h"><div>Agent</div><div>Open</div><div>Won</div><div>Calls</div><div>Overdue</div></div>
          {d.agents.length === 0 && <Empty title="No agents yet" hint="Add agents in Team." />}
          {d.agents.map((a) => (
            <div className="lb-row" key={a.id}>
              <div className="row"><Avatar name={a.name} size="sm" /><b>{a.name}</b></div>
              <div className="mono">{a.open}</div><div className="mono" style={{ color: "var(--ok)", fontWeight: 600 }}>{a.won}</div><div className="mono">{a.calls7}</div>
              <div className="mono" style={{ color: a.overdue ? "var(--bad)" : undefined, fontWeight: a.overdue ? 600 : 400 }}>{a.overdue}</div>
            </div>
          ))}
        </div>
      )}
      <p className="muted small" style={{ marginTop: 18 }}>{Object.entries(d.by_status).map(([s, n]) => `${STATUSES[s]}: ${n}`).join(" · ")}</p>
    </>
  );
}
