import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, Download, KanbanSquare, List, Plus, Search, Undo2, Upload, UserCog, Users, X, CalendarClock } from "lucide-react";
import { api, can, download, STATUSES, upload, User } from "../api";
import { DealModal } from "../components";
import { FU_KINDS, Project, Source, toLocalInput } from "../Sales";
import { Avatar, Empty, Modal, SkelRows, SourceTag, StatusBadge, fmtDateTime, isOverdue, timeAgo, useFetch, useToast } from "../ui";

type Lead = { id: number; name: string; phone: string; status: string; city: string; interest: string; budget: string; source_name: string | null; assigned_to: number | null; assigned_to_name: string | null; next_followup_at: string | null; created_at: string };
type Page = { results: Lead[]; count: number };
const COLS = ["new", "contacted", "interested", "site_visit", "negotiation", "won", "lost", "unreachable"];
const PAGE = 15;

function NewLeadModal({ user, onClose, onDone }: { user: User; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const nav = useNavigate();
  const mgr = can(user, "leads.view_all");
  const sources = useFetch(() => api<Source[]>("/sources/"), []);
  const projects = useFetch(() => api<Project[]>("/projects/"), []);
  const agents = useFetch(() => (can(user, "leads.assign") ? api<{ id: number; name: string }[]>("/auth/agents/") : Promise.resolve([])), []);
  const [f, setF] = useState({ name: "", phone: "", email: "", city: "", interest: "", budget: "", message: "", source: "", project: "", assign_to: "", followup_at: "", followup_kind: "call" });
  const [err, setErr] = useState(""); const [dup, setDup] = useState<number | null>(null); const [busy, setBusy] = useState(false);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const manual = (sources.data ?? []).filter((s) => s.kind === "manual" || s.kind === "website");
  async function save(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErr(""); setDup(null);
    const body: Record<string, unknown> = { ...f, project: f.project ? Number(f.project) : null, followup_at: f.followup_at ? new Date(f.followup_at).toISOString() : undefined };
    for (const k of ["source", "assign_to"]) if (!body[k]) delete body[k];
    try { const l = await api<{ id: number }>("/leads/", { method: "POST", body }); toast("Lead added"); onDone(); onClose(); nav(`/leads/${l.id}`); }
    catch (x: any) { setErr(x.message); if (x.status === 409) setDup(x.data?.lead ?? null); } finally { setBusy(false); }
  }
  return (
    <Modal title="Add a lead" onClose={onClose} footer={<><button className="btn secondary" onClick={onClose}>Cancel</button><button className="btn" form="newlead" disabled={busy}>{busy ? "Saving…" : "Add lead"}</button></>}>
      <form id="newlead" onSubmit={save} style={{ display: "grid", gap: 14 }}>
        <div className="form-2"><label className="field">Name<input value={f.name} onChange={set("name")} autoFocus /></label><label className="field">Phone *<input value={f.phone} onChange={set("phone")} required placeholder="98765 43210" inputMode="tel" /></label></div>
        <div className="form-2">
          <label className="field">Where did they come from?<select value={f.source} onChange={set("source")}><option value="">Manual entry</option>{manual.filter((s) => s.name !== "Manual entry").map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
          <label className="field">Project<select value={f.project} onChange={set("project")}><option value="">Not decided</option>{(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        </div>
        <div className="form-2"><label className="field">Email<input type="email" value={f.email} onChange={set("email")} /></label><label className="field">City<input value={f.city} onChange={set("city")} /></label></div>
        <div className="form-2"><label className="field">Looking for<input value={f.interest} onChange={set("interest")} placeholder="Plot, villa, 2BHK…" /></label><label className="field">Budget<input value={f.budget} onChange={set("budget")} placeholder="20 – 30 L" /></label></div>
        <label className="field">Notes<textarea rows={2} value={f.message} onChange={set("message")} /></label>
        {mgr && (agents.data?.length ?? 0) > 0 && (
          <label className="field">Give to<select value={f.assign_to} onChange={set("assign_to")}><option value="">New leads (assign later)</option>{agents.data!.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
        )}
        {(!mgr || f.assign_to) && (
          <div className="form-2">
            <label className="field">First follow-up<input type="datetime-local" value={f.followup_at} min={toLocalInput(new Date())} onChange={set("followup_at")} /></label>
            <label className="field">Type<select value={f.followup_kind} onChange={set("followup_kind")}>{Object.entries(FU_KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          </div>
        )}
        {err && <p className="err-text">{err} {dup && <button type="button" className="linkbtn" style={{ color: "var(--brand)" }} onClick={() => { onClose(); nav(`/leads/${dup}`); }}>Open that lead</button>}</p>}
      </form>
    </Modal>
  );
}

type Preview = { preview: { row: number; name: string; phone: string; city: string; campaign: string; status: string }[]; counts: Record<string, number>; columns: string[]; source: string; total: number };

/** Upload a Facebook / Instagram / Google lead export (or any sheet saved as CSV): preview first, then import. */
function ImportModal({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const sources = useFetch(() => api<Source[]>("/sources/"), []);
  const [file, setFile] = useState<File | null>(null);
  const [source, setSource] = useState("");
  const [pv, setPv] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function run(commit: boolean) {
    if (!file) return;
    setBusy(true); setErr("");
    const fd = new FormData(); fd.append("file", file); if (source) fd.append("source", source); if (commit) fd.append("commit", "1");
    try {
      const r = await upload<any>("/leads/import/", fd);
      if (commit) { toast(`${r.created} new lead${r.created === 1 ? "" : "s"} added from ${r.source}${r.duplicates ? ` · ${r.duplicates} already existed` : ""}`); onDone(); onClose(); }
      else setPv(r);
    } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  }
  const c = pv?.counts ?? {};
  return (
    <Modal title="Import leads from a file" onClose={onClose}
      footer={<><button className="btn secondary" onClick={onClose}>Cancel</button>
        {pv ? <button className="btn" disabled={busy || !c.new} onClick={() => run(true)}>{busy ? "Importing…" : `Import ${c.new ?? 0} new lead${c.new === 1 ? "" : "s"}`}</button>
          : <button className="btn" disabled={busy || !file} onClick={() => run(false)}>{busy ? "Reading…" : "Check file"}</button>}</>}>
      <div style={{ display: "grid", gap: 12 }}>
        <p className="muted small" style={{ margin: 0 }}>Facebook / Instagram: Ads Manager → Leads Center (or the form in Meta Business Suite) → Download CSV. Google Ads: Lead form → Download leads. Any sheet works if it has a phone column. Numbers already in the system are not added twice.</p>
        <input type="file" accept=".csv,.tsv,.txt,text/csv" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setPv(null); }} aria-label="CSV file" />
        <label className="field">Source<select value={source} onChange={(e) => { setSource(e.target.value); setPv(null); }}><option value="">Detect automatically</option>{(sources.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        {err && <p className="err-text">{err}</p>}
        {pv && <>
          <div className="row wrap"><span className="tag" style={{ color: "var(--ok)" }}>{c.new ?? 0} new</span><span className="tag">{c.duplicate ?? 0} already leads</span>{!!c.invalid && <span className="tag" style={{ color: "var(--warn)" }}>{c.invalid} without a phone</span>}<span className="muted small">Source: {pv.source} · columns found: {pv.columns.join(", ")}</span></div>
          <div className="table-wrap" style={{ maxHeight: 260, overflow: "auto" }}>
            <table><thead><tr><th>Row</th><th>Name</th><th>Phone</th><th>City</th><th>Campaign</th><th></th></tr></thead>
              <tbody>{pv.preview.map((r) => <tr key={r.row}><td>{r.row}</td><td>{r.name}</td><td className="mono">{r.phone}</td><td>{r.city}</td><td>{r.campaign}</td>
                <td>{r.status === "new" ? <span style={{ color: "var(--ok)" }}>New</span> : r.status === "duplicate" ? <span className="muted">Already a lead</span> : <span style={{ color: "var(--warn)" }}>No phone</span>}</td></tr>)}</tbody></table>
          </div>
          {pv.total > pv.preview.length && <span className="muted small">Showing the first {pv.preview.length} of {pv.total} rows.</span>}
        </>}
      </div>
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
  const [importing, setImporting] = useState(false);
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
      toast(r.updated === 0 ? "Nothing changed: they were already there." : `${r.updated} lead${s} ${r.agent ? `reassigned to ${r.agent.name}` : "returned to New leads"}${r.skipped ? ` (${r.skipped} already there)` : ""}`);
      setAsk(null); clearSel(); setTarget(""); load();
    } catch (e: any) { toast(e.message, "err"); }
    finally { setSaving(false); }
  }
  /** Everything that matches the current filters, on every page (not just the rows on screen). */
  async function runExport() {
    setExporting(true);
    try { await download(`/leads/export/?${filterQuery()}`, `leads-${toLocalInput(new Date()).slice(0, 10)}.csv`); toast(`${count} lead${count === 1 ? "" : "s"} exported`); }
    catch (e: any) { toast(e.message, "err"); }
    finally { setExporting(false); }
  }
  const targetName = agents.find((a) => String(a.id) === target)?.name ?? "";

  const set = (k: string, v: string) => { const n = new URLSearchParams(sp); v ? n.set(k, v) : n.delete(k); if (k !== "page") n.delete("page"); setSp(n); };

  const [exporting, setExporting] = useState(false);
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
          {can(user, "leads.import") && <button className="btn secondary" onClick={() => setImporting(true)}><Upload size={16} /> Import</button>}
          {can(user, "leads.export") && <button className="btn secondary" disabled={exporting || loading || !count} onClick={runExport} title={filtered ? "Download the leads that match your filters as a CSV file" : "Download all leads as a CSV file"}><Download size={16} /> {exporting ? "Exporting…" : "Export"}</button>}
          <button className="btn" onClick={() => setAdding(true)}><Plus size={16} /> Add lead</button>
        </div>
      </div>

      <div className="stack" style={{ gap: 14, marginBottom: 16 }}>
        <div className="row wrap">
          <form className="search" style={{ maxWidth: 340 }} onSubmit={(e) => { e.preventDefault(); set("search", q); }}>
            <Search size={16} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter by name, phone, city…" aria-label="Filter leads" />
          </form>
          {canAssign && <select value={agent} onChange={(e) => set("assigned_to", e.target.value)} aria-label="Agent"><option value="">All agents</option><option value="none">Unassigned</option>{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>}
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
          <button className="btn secondary" disabled={saving} onClick={() => setAsk({ agent: null })} title="Take them off their agent and put them back in New leads, to be assigned again"><Undo2 size={15} /> Return to New leads</button>
          <button className="btn ghost" onClick={clearSel}><X size={14} /> Clear</button>
        </div>
      )}
      {ask && (
        <Modal title={ask.agent ? "Reassign these leads?" : "Return these leads to New leads?"} onClose={() => !saving && setAsk(null)}
          footer={<><button className="btn secondary" disabled={saving} onClick={() => setAsk(null)}>Cancel</button><button className="btn" disabled={saving} onClick={runBulk}>{saving ? "Working…" : ask.agent ? `Reassign ${selCount}` : `Return ${selCount}`}</button></>}>
          {ask.agent
            ? <p style={{ margin: 0 }}><b>{selCount} lead{selCount === 1 ? "" : "s"}</b> will move to <b>{targetName}</b>. Their open follow-ups move too, and the current owners are told.</p>
            : <p style={{ margin: 0 }}><b>{selCount} lead{selCount === 1 ? "" : "s"}</b> will go back to New leads and stay there until you assign {selCount === 1 ? "it" : "them"} again.</p>}
          {allMatching && <p className="muted small" style={{ margin: 0 }}>This includes leads on other pages: everything that matches your current filters.</p>}
        </Modal>
      )}
      {dealFor !== null && <DealModal onClose={() => setDealFor(null)} onConfirm={(v) => { const id = dealFor; setDealFor(null); doMove(id, "won", v); }} />}
      {adding && <NewLeadModal user={user} onClose={() => setAdding(false)} onDone={load} />}
      {importing && <ImportModal onClose={() => setImporting(false)} onDone={load} />}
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
