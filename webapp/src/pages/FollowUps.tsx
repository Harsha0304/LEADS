import { useState } from "react";
import { Link } from "react-router-dom";
import { CalendarClock, CheckCheck, PartyPopper, Trash2 } from "lucide-react";
import { api, can, User } from "../api";
import { FollowUpDoneModal, FU_KINDS, OUTCOMES, inHours, toLocalInput } from "../Sales";
import { Avatar, Empty, SkelRows, fmtDateTime, useFetch, useToast } from "../ui";

type FU = { id: number; lead: number; lead_name: string; lead_phone: string; lead_status: string; agent: number; agent_name: string; kind: string; due_at: string; note: string; done: boolean; done_at: string | null; outcome: string; outcome_note: string };
const TABS = [["overdue", "Overdue"], ["today", "Today"], ["upcoming", "Upcoming"], ["done", "Done (14 days)"]] as const;

function Reschedule({ fu, onDone }: { fu: FU; onDone: () => void }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [custom, setCustom] = useState("");
  const move = async (d: Date) => {
    try { await api(`/followups/${fu.id}/`, { method: "PATCH", body: { due_at: d.toISOString() } }); toast(`Moved to ${fmtDateTime(d.toISOString())}`); setOpen(false); onDone(); }
    catch (x: any) { toast(x.message, "err"); }
  };
  if (!open) return <button className="btn secondary sm" onClick={() => setOpen(true)}><CalendarClock size={14} /> Reschedule</button>;
  return (
    <div className="chips" style={{ alignItems: "center" }}>
      <button className="chip" onClick={() => move(inHours(1))}>+1 hour</button>
      <button className="chip" onClick={() => move(inHours(24, 10))}>Tomorrow 10 AM</button>
      <button className="chip" onClick={() => move(inHours(72, 10))}>In 3 days</button>
      <input type="datetime-local" value={custom} min={toLocalInput(new Date())} onChange={(e) => setCustom(e.target.value)} aria-label="New time" />
      <button className="btn sm" disabled={!custom} onClick={() => move(new Date(custom))}>Set</button>
      <button className="btn ghost sm" onClick={() => setOpen(false)}>Cancel</button>
    </div>
  );
}

export default function FollowUps({ user }: { user: User }) {
  const toast = useToast();
  const mgr = can(user, "leads.view_all");
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("overdue");
  const [agent, setAgent] = useState("");
  const agents = useFetch(() => (mgr ? api<{ id: number; name: string }[]>("/auth/agents/") : Promise.resolve([])), [mgr]);
  const q = agent ? `&agent=${agent}` : "";
  const counts = useFetch(() => Promise.all(["overdue", "today", "upcoming"].map((w) => api<FU[]>(`/followups/?when=${w}${q}`).then((r) => r.length))), [agent]);
  const { data, loading, reload } = useFetch(() => api<FU[]>(`/followups/?when=${tab}${q}`), [tab, agent]);
  const [closing, setClosing] = useState<FU | null>(null);
  const refresh = () => { reload(); counts.reload(); };
  // "today" also returns overdue ones; show only those still ahead today in that tab.
  const rows = (data ?? []).filter((f) => tab !== "today" || new Date(f.due_at).getTime() >= Date.now());
  const n = counts.data ?? [0, 0, 0];
  const todayCount = Math.max(0, n[1] - n[0]);

  async function remove(f: FU) {
    if (!confirm(`Delete the follow-up with ${f.lead_name}?`)) return;
    try { await api(`/followups/${f.id}/`, { method: "DELETE" }); toast("Follow-up deleted"); refresh(); } catch (x: any) { toast(x.message, "err"); }
  }

  return (
    <>
      <div className="page-head">
        <div><h1>Follow-ups</h1><p>{n[0] ? `${n[0]} overdue · ` : ""}{todayCount} due today · {n[2]} upcoming</p></div>
        {mgr && <select value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="Agent"><option value="">Everyone</option>{(agents.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>}
      </div>
      <div className="card">
        <div className="tabs" role="tablist">
          {TABS.map(([k, label], i) => (
            <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{label}{i < 3 && <span className="n" style={k === "overdue" && n[0] ? { background: "var(--bad)", color: "#fff" } : undefined}>{i === 1 ? todayCount : n[i]}</span>}</button>
          ))}
        </div>
        {loading ? <SkelRows /> : rows.length === 0 ? (
          <Empty icon={<PartyPopper size={24} />} title={tab === "overdue" ? "Nothing overdue" : tab === "done" ? "Nothing closed recently" : "Nothing here"} hint="Schedule follow-ups from any lead." />
        ) : rows.map((f) => (
          <div key={f.id} className={`fu-row ${tab === "overdue" ? "late" : ""}`} style={{ flexWrap: "wrap" }}>
            <Avatar name={f.lead_name || f.lead_phone} />
            <div className="grow" style={{ minWidth: 200 }}>
              <Link to={`/leads/${f.lead}`}><b>{f.lead_name || f.lead_phone}</b></Link> <span className="tag">{FU_KINDS[f.kind] ?? f.kind}</span>
              <div className="t2 small">{fmtDateTime(f.due_at)}{f.note ? ` · ${f.note}` : ""}{mgr ? ` · ${f.agent_name}` : ""}</div>
              {f.done && <div className="small" style={{ color: "var(--ok)" }}>✓ {OUTCOMES[f.outcome] ?? "Done"}{f.outcome_note ? ` · ${f.outcome_note}` : ""}</div>}
            </div>
            {!f.done && <>
              <Reschedule fu={f} onDone={refresh} />
              <button className="btn sm" onClick={() => setClosing(f)}><CheckCheck size={14} /> Done</button>
              <button className="btn ghost sm" aria-label="Delete follow-up" title="Delete" onClick={() => remove(f)}><Trash2 size={14} /></button>
            </>}
          </div>
        ))}
      </div>
      {closing && <FollowUpDoneModal fu={closing} onClose={() => setClosing(null)} onDone={refresh} />}
    </>
  );
}
