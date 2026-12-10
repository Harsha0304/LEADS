import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, KanbanSquare, List, Plus, Search, Undo2, UserCog, Users, X, CalendarClock } from "lucide-react";
import { api, can, STATUSES, User } from "../api";
import { DealModal } from "../components";
import { Avatar, Empty, Modal, SkelRows, SourceTag, StatusBadge, fmtDateTime, isOverdue, timeAgo, useToast } from "../ui";

type Lead = { id: number; name: string; phone: string; status: string; city: string; interest: string; budget: string; source_name: string | null; assigned_to: number | null; assigned_to_name: string | null; next_followup_at: string | null; created_at: string };
type Page = { results: Lead[]; count: number };
const COLS = ["new", "contacted", "interested", "site_visit", "negotiation", "won", "lost", "unreachable"];
const PAGE = 15;

function NewLeadModal({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [f, setF] = useState({ name: "", phone: "", email: "", city: "", interest: "", budget: "", message: "" });
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  async function save(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try { await api("/leads/", { method: "POST", body: f }); toast("Lead created"); onDone(); onClose(); }
    catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  }
  return (
    <Modal title="Add a lead" onClose={onClose} footer={<><button className="btn secondary" onClick={onClose}>Cancel</button><button className="btn" form="newlead" disabled={busy}>{busy ? "Saving…" : "Create lead"}</button></>}>
      <form id="newlead" onSubmit={save} style={{ display: "grid", gap: 14 }}>
        <div className="form-2"><label className="field">Name<input value={f.name} onChange={set("name")} autoFocus /></label><label className="field">Phone *<input value={f.phone} onChange={set("phone")} required placeholder="98765 43210" /></label></div>
        <div className="form-2"><label className="field">Email<input type="email" value={f.email} onChange={set("email")} /></label><label className="field">City<input value={f.city} onChange={set("city")} /></label></div>
        <div className="form-2"><label className="field">Interested in<input value={f.interest} onChange={set("interest")} placeholder="3BHK, plot…" /></label><label className="field">Budget<input value={f.budget} onChange={set("budget")} placeholder="80L – 1Cr" /></label></div>
        <label className="field">Notes<textarea rows={2} value={f.message} onChange={set("message")} /></label>
        {err && <p className="err-text">{err}</p>}
      </form>
    </Modal>
  );
}

function Board({ leads, onMove }: { leads: Lead[]; onMove: (id: number, status: string) => void }) {
  const nav = useNavigate();
  const [over, setOver] = useState<string | null>(null);
  const [drag, setDrag] = useState<number | null>(null);
  return (
    <div className="board">
      {COLS.map((c) => {
        const items = leads.filter((l) => l.status === c);
        return (
          <div key={c} className={`col ${over === c ? "over" : ""}`}
            onDragOver={(e) => { e.preventDefault(); setOver(c); }} onDragLeave={() => setOver((o) => (o === c ? null : o))}
            onDrop={(e) => { e.preventDefault(); setOver(null); const id = Number(e.dataTransfer.getData("text/plain")); const l = leads.find((x) => x.id === id); if (l && l.status !== c) onMove(id, c); }}>
            <div className="col-head"><StatusBadge status={c} /><span className="count">{items.length}</span></div>
            <div className="col-body">
              {items.length === 0 && <div className="muted small" style={{ textAlign: "center", padding: "18px 0" }}>Drop leads here</div>}
              {items.map((l) => (
                <div key={l.id} className={`lcard ${drag === l.id ? "drag" : ""}`} draggable onClick={() => nav(`/leads/${l.id}`)} role="link" tabIndex={0}
                  onKeyDown={(e) => e.key === "Enter" && nav(`/leads/${l.id}`)}
                  onDragStart={(e) => { e.dataTransfer.setData("text/plain", String(l.id)); setDrag(l.id); }} onDragEnd={() => setDrag(null)}>
                  <div className="row between"><b>{l.name || l.phone}</b>{l.assigned_to_name && <Avatar name={l.assigned_to_name} size="sm" />}</div>
                  <div className="t2 small">{[l.interest, l.city].filter(Boolean).join(" · ") || l.phone}</div>
                  <div className="meta">
                    <SourceTag name={l.source_name} />
                    {l.next_followup_at
                      ? <span className={isOverdue(l.next_followup_at) ? "late-flag" : ""}><CalendarClock size={12} style={{ verticalAlign: -2 }} /> {fmtDateTime(l.next_followup_at)}</span>
                      : <span>{timeAgo(l.created_at)}</span>}
                  </div>
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export default function Leads({ user }: { user: User }) {
  const [sp, setSp] = useSearchParams();
  const toast = useToast();
  const view = sp.get("view") === "board" && can(user, "pipeline.board") ? "board" : "table";
  const status = sp.get("status") ?? "";
  const search = sp.get("search") ?? "";
  const agent = sp.get("assigned_to") ?? "";
  const page = Number(sp.get("page") ?? 1);
  const mgr = can(user, "leads.view_all");
  const canBoard = can(user, "pipeline.board");
  const [q, setQ] = useState(search);
  const [rows, setRows] = useState<Lead[]>([]);
  const [count, setCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [agents, setAgents] = useState<{ id: number; name: string }[]>([]);
  const [adding, setAdding] = useState(false);
  const canAssign = can(user, "leads.assign");
  // bulk reassign: ticked lead ids (kept while paging), or "everything that matches the filters"
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [allMatching, setAllMatching] = useState(false);
  const [target, setTarget] = useState("");
  const [ask, setAsk] = useState<null | { agent: number | null }>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => setQ(search), [search]);
  useEffect(() => { if (canAssign) api<{ id: number; name: string }[]>("/auth/agents/").then(setAgents).catch(() => {}); }, [canAssign]);

  /** The filters shared by the list and by "reassign everything that matches" (so both always agree). */
  const filterQuery = () => {
    const p = new URLSearchParams();
    if (status && view === "table") p.set("status", status);
    if (search) p.set("search", search);
    if (agent === "none") p.set("pool", "1"); else if (agent) p.set("assigned_to", agent);
    return p;
  };
  const load = () => {
    const p = filterQuery();
    if (view === "board") p.set("page_size", "200"); else { p.set("page", String(page)); p.set("page_size", String(PAGE)); }
    setLoading(true);
    api<Page>(`/leads/?${p}`).then((d) => { setRows(d.results); setCount(d.count); })
      .catch((e) => { if (page > 1 && e.status === 404) set("page", ""); else toast(e.message, "err"); }) // page vanished after a bulk move
      .finally(() => setLoading(false));
  };
  useEffect(load, [sp.toString()]);
  useEffect(() => { setSel(new Set()); setAllMatching(false); }, [status, search, agent, view]); // a new filter = a new selection

  const pageIds = rows.map((l) => l.id);
  const pageAll = pageIds.length > 0 && pageIds.every((id) => sel.has(id));
  const selCount = allMatching ? count : sel.size;
  const clearSel = () => { setSel(new Set()); setAllMatching(false); };
  const togglePage = () => { setAllMatching(false); setSel((s) => { const n = new Set(s); pageIds.forEach((id) => (pageAll ? n.delete(id) : n.add(id))); return n; }); };
  const toggleOne = (id: number) => { setAllMatching(false); setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; }); };

  async function runBulk() {
    if (!ask) return;
    setSaving(true);
    try {
      const r = await api<{ updated: number; skipped: number; agent: { id: number; name: string } | null }>(
        `/leads/bulk-assign/${allMatching ? `?${filterQuery()}` : ""}`,
        { method: "POST", body: { agent: ask.agent, ...(allMatching ? { all_matching: true } : { ids: [...sel] }) } });
      const s = r.updated === 1 ? "" : "s";
      toast(r.updated === 0 ? "Nothing changed: they were already there." : `${r.updated} lead${s} ${r.agent ? `reassigned to ${r.agent.name}` : "returned to the pool"}${r.skipped ? ` (${r.skipped} already there)` : ""}`);
      setAsk(null); clearSel(); setTarget(""); load();
    } catch (e: any) { toast(e.message, "err"); }
    finally { setSaving(false); }
  }
  const targetName = agents.find((a) => String(a.id) === target)?.name ?? "";

  const set = (k: string, v: string) => { const n = new URLSearchParams(sp); v ? n.set(k, v) : n.delete(k); if (k !== "page") n.delete("page"); setSp(n); };

  const [dealFor, setDealFor] = useState<number | null>(null);
  async function doMove(id: number, to: string, deal_value?: string) {
    const prev = rows;
    setRows((r) => r.map((l) => (l.id === id ? { ...l, status: to } : l)));
    try { await api(`/leads/${id}/activities/`, { method: "POST", body: { body: `Moved to ${STATUSES[to]} on the pipeline board`, status: to, deal_value: deal_value || undefined } }); toast(`Moved to ${STATUSES[to]}`); }
    catch (e: any) { setRows(prev); toast(e.message, "err"); }
  }
  const move = (id: number, to: string) => (to === "won" ? setDealFor(id) : doMove(id, to));

  const pages = Math.max(1, Math.ceil(count / PAGE));
  const filtered = !!(status || search || agent);

  return (
    <>
      <div className="page-head">
        <div><h1>{view === "board" ? "Pipeline" : "Leads"}</h1><p>{loading ? "Loading…" : `${count} lead${count === 1 ? "" : "s"}${filtered ? " match your filters" : ""}`}</p></div>
        <div className="row wrap">
          <div className="seg" role="tablist" aria-label="View">
            <button className={view === "table" ? "on" : ""} onClick={() => set("view", "")}><List size={15} /> List</button>
            {canBoard && <button className={view === "board" ? "on" : ""} onClick={() => set("view", "board")}><KanbanSquare size={15} /> Board</button>}
          </div>
          <button className="btn" onClick={() => setAdding(true)}><Plus size={16} /> Add lead</button>
        </div>
      </div>

      <div className="stack" style={{ gap: 14, marginBottom: 16 }}>
        <div className="row wrap">
          <form className="search" style={{ maxWidth: 340 }} onSubmit={(e) => { e.preventDefault(); set("search", q); }}>
            <Search size={16} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter by name, phone, city…" aria-label="Filter leads" />
          </form>
          {canAssign && <select value={agent} onChange={(e) => set("assigned_to", e.target.value)} aria-label="Agent"><option value="">All agents</option><option value="none">Unassigned (in the pool)</option>{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>}
          {filtered && <button className="btn ghost sm" onClick={() => setSp(view === "board" ? { view: "board" } : {})}><X size={14} /> Clear filters</button>}
        </div>
        {view === "table" && (
          <div className="chips">
            <button className={`chip ${!status ? "on" : ""}`} onClick={() => set("status", "")}>All</button>
            {COLS.map((s) => <button key={s} className={`chip ${status === s ? "on" : ""}`} onClick={() => set("status", s)}>{STATUSES[s]}</button>)}
          </div>
        )}
      </div>

      {view === "board" ? (
        loading ? <div className="card"><SkelRows n={5} /></div> : <Board leads={rows} onMove={move} />
      ) : (
        <div className="card">
          {loading ? <SkelRows n={8} /> : rows.length === 0 ? (
            <Empty icon={<Users size={24} />} title={filtered ? "No leads match" : "No leads yet"} hint={filtered ? "Try clearing a filter." : "Leads from your ads and website forms will appear here."}
              action={<button className="btn" onClick={() => setAdding(true)}><Plus size={16} /> Add a lead</button>} />
          ) : (
            <>
              {canAssign && pageAll && count > rows.length && !allMatching && (
                <div className="sel-banner">All {rows.length} leads on this page are selected.
                  <button className="linklike" onClick={() => setAllMatching(true)}>Select all {count} leads that match{filtered ? " your filters" : ""}</button></div>
              )}
              {canAssign && allMatching && (
                <div className="sel-banner">All {count} matching leads are selected, on every page. <button className="linklike" onClick={clearSel}>Clear selection</button></div>
              )}
              <div className="table-wrap">
                <table className="tbl dense">
                  <thead><tr>
                    {canAssign && <th className="sel-cell"><input type="checkbox" className="chk" checked={pageAll || allMatching} onChange={togglePage} aria-label="Select all leads on this page" title="Select all on this page" /></th>}
                    <th>Lead</th><th>Status</th><th className="hide-sm">Interest</th><th className="hide-sm">Source</th>{mgr && <th>Agent</th>}<th>Next follow-up</th><th className="hide-sm">Received</th></tr></thead>
                  <tbody>
                    {rows.map((l) => <Row key={l.id} l={l} mgr={mgr} pick={canAssign ? { on: allMatching || sel.has(l.id), toggle: () => toggleOne(l.id) } : undefined} />)}
                  </tbody>
                </table>
              </div>
              <div className="pager">
                <span>Showing {(page - 1) * PAGE + 1}–{Math.min(page * PAGE, count)} of {count}</span>
                <div className="row"><button className="btn secondary sm" disabled={page <= 1} onClick={() => set("page", String(page - 1))}><ChevronLeft size={15} /> Prev</button><span>{page} / {pages}</span><button className="btn secondary sm" disabled={page >= pages} onClick={() => set("page", String(page + 1))}>Next <ChevronRight size={15} /></button></div>
              </div>
            </>
          )}
        </div>
      )}
      {canAssign && view === "table" && selCount > 0 && (
        <div className="bulkbar" role="region" aria-label="Reassign the selected leads">
          <b>{selCount} lead{selCount === 1 ? "" : "s"} selected</b>
          <select value={target} onChange={(e) => setTarget(e.target.value)} aria-label="Reassign to"><option value="">Reassign to…</option>{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
          <button className="btn" disabled={!target || saving} onClick={() => setAsk({ agent: Number(target) })}><UserCog size={15} /> Reassign</button>
          <button className="btn secondary" disabled={saving} onClick={() => setAsk({ agent: null })} title="Put them back in the New leads pool so any agent can claim them"><Undo2 size={15} /> Return to pool</button>
          <button className="btn ghost" onClick={clearSel}><X size={14} /> Clear</button>
        </div>
      )}
      {ask && (
        <Modal title={ask.agent ? "Reassign these leads?" : "Return these leads to the pool?"} onClose={() => !saving && setAsk(null)}
          footer={<><button className="btn secondary" disabled={saving} onClick={() => setAsk(null)}>Cancel</button><button className="btn" disabled={saving} onClick={runBulk}>{saving ? "Working…" : ask.agent ? `Reassign ${selCount}` : `Return ${selCount}`}</button></>}>
          {ask.agent
            ? <p style={{ margin: 0 }}><b>{selCount} lead{selCount === 1 ? "" : "s"}</b> will move to <b>{targetName}</b>. Their open follow-ups move too, and the current owners are told.</p>
            : <p style={{ margin: 0 }}><b>{selCount} lead{selCount === 1 ? "" : "s"}</b> will go back to the New leads pool, where any agent can claim {selCount === 1 ? "it" : "them"}.</p>}
          {allMatching && <p className="muted small" style={{ margin: 0 }}>This includes leads on other pages: everything that matches your current filters.</p>}
        </Modal>
      )}
      {dealFor !== null && <DealModal onClose={() => setDealFor(null)} onConfirm={(v) => { const id = dealFor; setDealFor(null); doMove(id, "won", v); }} />}
      {adding && <NewLeadModal onClose={() => setAdding(false)} onDone={load} />}
    </>
  );
}

function Row({ l, mgr, pick }: { l: Lead; mgr: boolean; pick?: { on: boolean; toggle: () => void } }) {
  const nav = useNavigate();
  return (
    <tr className={pick?.on ? "picked" : ""} onClick={() => nav(`/leads/${l.id}`)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && e.target === e.currentTarget && nav(`/leads/${l.id}`)}>
      {pick && <td className="sel-cell" onClick={(e) => e.stopPropagation()}><input type="checkbox" className="chk" checked={pick.on} onChange={pick.toggle} aria-label={`Select ${l.name || l.phone}`} /></td>}
      <td><div className="person"><Avatar name={l.name || l.phone} /><div><b>{l.name || "(no name)"}</b><span>{l.phone}{l.city ? ` · ${l.city}` : ""}</span></div></div></td>
      <td><StatusBadge status={l.status} /></td>
      <td className="hide-sm t2">{[l.interest, l.budget].filter(Boolean).join(" · ") || "—"}</td>
      <td className="hide-sm"><SourceTag name={l.source_name} /></td>
      {mgr && <td>{l.assigned_to_name ? <div className="row"><Avatar name={l.assigned_to_name} size="sm" />{l.assigned_to_name}</div> : <span className="tag" style={{ color: "var(--warn)" }}>Unassigned</span>}</td>}
      <td className="nowrap">{l.next_followup_at ? <span className={isOverdue(l.next_followup_at) ? "late-flag" : ""}>{fmtDateTime(l.next_followup_at)}{isOverdue(l.next_followup_at) && <small style={{ display: "block" }}>overdue</small>}</span> : <span className="muted">—</span>}</td>
      <td className="hide-sm muted nowrap">{timeAgo(l.created_at)}</td>
    </tr>
  );
}
void Link;
