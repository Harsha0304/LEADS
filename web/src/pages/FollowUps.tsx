import { Link } from "react-router-dom";
import { CheckCheck, PartyPopper, Phone } from "lucide-react";
import { api } from "../api";
import { Avatar, Empty, SkelRows, fmtDateTime, useFetch, useToast } from "../ui";

type FU = { id: number; lead: number; lead_name: string; lead_phone: string; due_at: string; note: string };

export default function FollowUps() {
  const toast = useToast();
  const { data, loading, reload } = useFetch(() => api<FU[]>("/followups/?done=false"), []);
  const now = Date.now();
  const endToday = new Date(); endToday.setHours(23, 59, 59, 999);
  const rows = data ?? [];
  const groups = [
    { key: "overdue", title: "Overdue", items: rows.filter((f) => new Date(f.due_at).getTime() < now), color: "var(--bad)" },
    { key: "today", title: "Due today", items: rows.filter((f) => { const t = new Date(f.due_at).getTime(); return t >= now && t <= endToday.getTime(); }), color: "var(--warn)" },
    { key: "later", title: "Upcoming", items: rows.filter((f) => new Date(f.due_at).getTime() > endToday.getTime()), color: "var(--muted)" },
  ];

  async function done(id: number) { await api(`/followups/${id}/`, { method: "PATCH", body: { done: true } }); toast("Nice — marked done"); reload(); }

  return (
    <>
      <div className="page-head"><div><h1>Follow-ups</h1><p>{rows.length ? `${rows.length} pending reminder${rows.length === 1 ? "" : "s"}` : "You're all caught up"}</p></div></div>
      <div className="card">
        {loading ? <SkelRows /> : rows.length === 0 ? <Empty icon={<PartyPopper size={24} />} title="Inbox zero" hint="No pending follow-ups. Schedule one from any lead." /> : groups.filter((g) => g.items.length).map((g) => (
          <div key={g.key}>
            <div className="group-title" style={{ color: g.color }}><span>{g.title}</span><span>{g.items.length}</span></div>
            {g.items.map((f) => (
              <div key={f.id} className={`fu-row ${g.key === "overdue" ? "late" : ""}`}>
                <Avatar name={f.lead_name || f.lead_phone} />
                <div className="grow"><Link to={`/leads/${f.lead}`}><b>{f.lead_name || f.lead_phone}</b></Link><div className="t2 small">{fmtDateTime(f.due_at)}{f.note ? ` · ${f.note}` : ""}</div></div>
                <a className="btn secondary sm hide-sm" href={`tel:${f.lead_phone}`}><Phone size={14} /> Call</a>
                <button className="btn sm" onClick={() => done(f.id)}><CheckCheck size={14} /> Done</button>
              </div>
            ))}
          </div>
        ))}
      </div>
    </>
  );
}
