import { FormEvent, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Building2, ExternalLink, FileText, Hand, Lock, MessageCircle, Share2, Trash2, Users } from "lucide-react";
import Chat from "../Chat";
import { DealModal, DeleteRecordingButton, inr } from "../components";
import { ArrowLeft, BellPlus, Calendar, Check, CheckCheck, Mail, MapPin, MessageSquareText, Mic, Pause, Phone, PhoneCall, Play, Smartphone, Wallet, Home, ArrowRightLeft, UserCog, Clock } from "lucide-react";
import { api, can, STATUSES, User } from "../api";
import { FollowUpDoneModal, FU_KINDS, Project, Share, ShareModal, WhatsAppComposer, inHours, shareUrl, toLocalInput } from "../Sales";
import { Avatar, Empty, SkelRows, SourceTag, StatusBadge, Skel, fmtDateTime, fmtDuration, isOverdue, timeAgo, useFetch, useToast } from "../ui";

type Lead = { phone_visible: boolean; mine: boolean; deal_value: string | null; wa_unread: number; window_open: boolean; first_contact_at: string | null; id: number; name: string; phone: string; email: string; city: string; budget: string; interest: string; message: string; status: string; source_name: string | null; campaign: string; assigned_to: number | null; assigned_to_name: string | null; created_at: string; project: number | null; project_name: string | null };
type Act = { id: number; kind: string; body: string; status_after: string; user_name: string | null; created_at: string };
type Rec = { id: string; agent_name: string; started_at: string; duration_seconds: number; consent_announced: boolean; source: string };
type FU = { id: number; due_at: string; note: string; done: boolean; kind: string };
const STEPS = ["new", "contacted", "interested", "site_visit", "negotiation", "won"];
const OUTCOMES = ["No answer", "Call back later", "Asked for price list", "Interested – sending details", "Site visit booked", "Not interested"];


function RecordingRow({ r, canDelete, onDeleted }: { r: Rec; canDelete: boolean; onDeleted: () => void }) {
  const toast = useToast();
  const [url, setUrl] = useState("");
  const load = () => api<{ url: string }>(`/recordings/${r.id}/url/`).then((d) => setUrl(d.url)).catch((e) => toast(e.message, "err"));
  return (
    <div className="rec">
      <button className="play" onClick={load} aria-label="Play recording" disabled={!!url}>{url ? <Pause size={16} /> : <Play size={16} />}</button>
      <div className="grow">
        <div><b>{fmtDateTime(r.started_at)}</b> <span className="muted">· {r.agent_name} · {fmtDuration(r.duration_seconds)}</span></div>
        <div className="row small" style={{ gap: 6, marginTop: 2 }}>
          <span className="tag">{r.source === "telephony" ? "Office line" : r.source === "manual" ? "Uploaded" : "App recording"}</span>
          {!r.consent_announced && <span className="tag" style={{ color: "var(--warn)" }}>Consent not confirmed</span>}
        </div>
        {url && <audio controls autoPlay src={url} />}
      </div>
      {canDelete && <DeleteRecordingButton id={r.id} onDone={onDeleted} />}
    </div>
  );
}

export default function LeadDetail({ user }: { user: User }) {
  const isManager = can(user, "leads.view_all");
  const canDelete = can(user, "records.delete");
  const navigate = useNavigate();
  const canAssign = can(user, "leads.assign");
  const canClaim = can(user, "leads.claim");
  const { id } = useParams();
  const toast = useToast();
  const lead = useFetch(() => api<Lead>(`/leads/${id}/`), [id]);
  const acts = useFetch(() => api<Act[]>(`/leads/${id}/activities/`), [id]);
  const recs = useFetch(() => api<{ results: Rec[] }>(`/recordings/?lead=${id}`), [id]);
  const fus = useFetch(() => api<FU[]>(`/followups/?lead=${id}&done=false`), [id]);
  const agents = useFetch(() => (canAssign ? api<{ id: number; name: string }[]>("/auth/agents/") : Promise.resolve([])), [canAssign]);
  const handlers = useFetch(() => api<{ handlers: { id: number; name: string; actions: number; calls: number; whatsapp: number }[]; ownership: { text: string; at: string; by: string }[] }>(`/leads/${id}/handlers/`).catch(() => ({ handlers: [], ownership: [] })), [id]);
  const shares = useFetch(() => api<Share[]>(`/leads/${id}/shares/`).catch(() => [] as Share[]), [id]);
  const projects = useFetch(() => api<Project[]>("/projects/").catch(() => [] as Project[]), []);
  const [tab, setTab] = useState<"timeline" | "whatsapp" | "recordings" | "followups" | "shared">("timeline");
  const [fuKind, setFuKind] = useState("call");
  const [closing, setClosing] = useState<FU | null>(null);
  const [waOpen, setWaOpen] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [deal, setDeal] = useState<null | ((v: string) => void)>(null);
  const [note, setNote] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [custom, setCustom] = useState("");

  const l = lead.data;
  if (lead.error) return <Empty title="Lead not found" hint="It may have been reassigned, or you don't have access." action={<Link className="btn" to="/leads">Back to leads</Link>} />;
  if (!l) return <div className="detail-grid"><div className="card card-pad"><Skel h={120} /></div><div className="card"><SkelRows /></div></div>;

  const refresh = () => { lead.reload(); acts.reload(); fus.reload(); handlers.reload(); shares.reload(); };
  const canWa = can(user, "whatsapp.personal");
  const canShare = can(user, "documents.share");
  async function setProject(pid: string) {
    try { await api(`/leads/${id}/`, { method: "PATCH", body: { project: pid ? Number(pid) : null } }); toast("Project updated"); lead.reload(); } catch (x: any) { toast(x.message, "err"); }
  }
  async function toggleShare(sh: Share) {
    try { await api(`/shares/${sh.id}/`, { method: "PATCH", body: { is_active: !sh.is_active } }); toast(sh.is_active ? "Link switched off" : "Link switched on"); shares.reload(); } catch (x: any) { toast(x.message, "err"); }
  }
  const unclaimed = !l.assigned_to;
  const canWork = isManager || l.mine;

  async function claim() {
    try { await api(`/leads/${id}/claim/`, { method: "POST" }); toast("Lead is yours. Contact them now!"); refresh(); }
    catch (e: any) { toast(e.message, "err"); lead.reload(); }
  }
  const post = async (body: Record<string, unknown>, okMsg: string) => {
    try { await api(`/leads/${id}/activities/`, { method: "POST", body }); toast(okMsg); refresh(); return true; }
    catch (e: any) { toast(e.message, "err"); return false; }
  };
  function changeStatus(s: string) {
    if (s === l!.status) return;
    if (s === "won") setDeal(() => (v: string) => { setDeal(null); post({ body: "", status: s, deal_value: v || undefined }, "Deal won!"); });
    else post({ body: "", status: s }, `Status → ${STATUSES[s]}`);
  }
  async function logUpdate(e: FormEvent) {
    e.preventDefault(); if (!note.trim() && !status) return;
    const send = async (deal_value?: string) => {
      setBusy(true);
      if (await post({ body: note, kind: "call", status: status || undefined, deal_value }, "Update saved")) { setNote(""); setStatus(""); }
      setBusy(false);
    };
    if (status === "won") setDeal(() => (v: string) => { setDeal(null); send(v || undefined); }); else send();
  }
  async function schedule(d: Date) {
    try { await api(`/leads/${id}/followup/`, { method: "POST", body: { due_at: d.toISOString(), note, kind: fuKind } }); toast(`Follow-up set for ${fmtDateTime(d.toISOString())}`); setCustom(""); refresh(); setTab("followups"); }
    catch (x: any) { toast(x.message, "err"); }
  }
  async function removeLead() {
    const who = l?.name || l?.phone || "this lead";
    if (!confirm(`Delete the lead "${who}" permanently?\n\nThis also deletes its call recordings, call logs, WhatsApp messages, follow-ups and history. It cannot be undone.`)) return;
    try {
      const r = await api<{ files_kept: number }>(`/leads/${id}/`, { method: "DELETE" });
      toast(r.files_kept ? `Lead deleted. ${r.files_kept} recording file(s) stay in storage (the storage keys cannot delete files).` : "Lead deleted");
      navigate("/leads");
    } catch (x: any) { toast(x.message, "err"); }
  }
  async function assign(agent: number) {
    try { await api(`/leads/${id}/assign/`, { method: "POST", body: { agent } }); toast("Lead reassigned"); refresh(); } catch (x: any) { toast(x.message, "err"); }
  }

  const curIdx = STEPS.indexOf(l.status);
  const dot = (k: string) => (k === "call" ? <PhoneCall size={12} /> : k === "status" ? <ArrowRightLeft size={12} /> : k === "assign" ? <UserCog size={12} /> : k === "whatsapp" ? <MessageCircle size={12} /> : <MessageSquareText size={12} />);

  return (
    <>
      <Link to="/leads" className="row small" style={{ marginBottom: 14, gap: 6 }}><ArrowLeft size={15} /> All leads</Link>
      <div className="detail-grid">
        <div className="stack">
          <div className="card card-pad">
            <div className="row" style={{ gap: 14, alignItems: "flex-start" }}>
              <Avatar name={l.name || l.phone} size="lg" />
              <div className="grow"><h2 style={{ fontSize: 19 }}>{l.name || "(no name)"}</h2><div style={{ marginTop: 6 }}><StatusBadge status={l.status} /></div></div>
            </div>
            {unclaimed && canClaim ? (
              <button className="btn" style={{ width: "100%", marginTop: 16 }} onClick={claim}><Hand size={16} /> Claim this lead</button>
            ) : canWork && (
              <p className="muted small row" style={{ margin: "16px 0 0", gap: 6, alignItems: "flex-start" }}><Smartphone size={14} style={{ flex: "none", marginTop: 2 }} /> Calls are placed from the Android app. Come back here to log what the customer said.</p>
            )}
            {canWork && !unclaimed && (canWa || canShare) && (
              <div className="row wrap" style={{ marginTop: 12 }}>
                {canWa && <button className="btn wa-btn" onClick={() => setWaOpen(true)}><MessageCircle size={16} /> WhatsApp</button>}
                {canShare && <button className="btn secondary" onClick={() => setShareOpen(true)}><Share2 size={16} /> Share brochure</button>}
              </div>
            )}
            {!l.phone_visible && <p className="muted small" style={{ margin: "10px 0 0" }}><Lock size={12} style={{ verticalAlign: -1 }} /> Number is hidden here. {canWa ? "WhatsApp opens on your own phone with the chat ready." : "Calls and WhatsApp go through the company lines."}</p>}
            <hr style={{ border: 0, borderTop: "1px solid var(--border)", margin: "18px 0" }} />
            <dl className="kv" style={{ margin: 0 }}>
              <dt><Phone size={13} /> Phone</dt><dd className="mono">{l.phone}</dd>
              {l.email && <><dt><Mail size={13} /> Email</dt><dd>{l.email}</dd></>}
              {l.city && <><dt><MapPin size={13} /> City</dt><dd>{l.city}</dd></>}
              <dt><Building2 size={13} /> Project</dt><dd>{canWork ? (
                <select value={l.project ?? ""} onChange={(e) => setProject(e.target.value)} aria-label="Project" style={{ padding: "3px 6px" }}><option value="">Not decided</option>{(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
              ) : (l.project_name ?? "—")}</dd>
              {l.interest && <><dt><Home size={13} /> Interest</dt><dd>{l.interest}</dd></>}
              {l.budget && <><dt><Wallet size={13} /> Budget</dt><dd>{l.budget}</dd></>}
              <dt>Source</dt><dd><SourceTag name={l.source_name} />{l.campaign && <div className="muted small">{l.campaign}</div>}</dd>
              <dt>Received</dt><dd>{fmtDateTime(l.created_at)}</dd>
              {l.deal_value && <><dt>Deal value</dt><dd><b>{inr(Number(l.deal_value))}</b></dd></>}
              <dt>Agent</dt><dd>{l.assigned_to_name ? <span className="row"><Avatar name={l.assigned_to_name} size="sm" />{l.assigned_to_name}</span> : <span style={{ color: "var(--warn)" }}>Unassigned</span>}</dd>
            </dl>
            {canAssign && (
              <label className="field" style={{ marginTop: 14 }}>Reassign to
                <select value={l.assigned_to ?? ""} onChange={(e) => assign(Number(e.target.value))}><option value="" disabled>Choose agent…</option>{(agents.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
              </label>
            )}
            {l.message && <div className="tag" style={{ display: "block", marginTop: 14, padding: 10, fontWeight: 400, fontStyle: "italic" }}>“{l.message}”</div>}
            {canDelete && <button className="btn ghost sm" style={{ marginTop: 14, color: "var(--bad)" }} onClick={removeLead}><Trash2 size={14} /> Delete lead</button>}
          </div>
          <div className="card card-pad">
            <h3 style={{ marginBottom: 10 }}><Users size={15} style={{ verticalAlign: -2 }} /> Handled by</h3>
            {(handlers.data?.handlers.length ?? 0) === 0 ? <span className="muted small">Nobody has worked on this lead yet.</span> : (
              <div style={{ display: "grid", gap: 10 }}>
                {handlers.data!.handlers.map((h) => (
                  <div className="row" key={h.id}><Avatar name={h.name} size="sm" /><div className="grow"><b>{h.name}</b><div className="muted small">{h.actions} actions · {h.calls} calls · {h.whatsapp} WhatsApp</div></div></div>
                ))}
              </div>
            )}
            {(handlers.data?.ownership.length ?? 0) > 0 && (
              <div className="muted small" style={{ marginTop: 12, display: "grid", gap: 4 }}>
                {handlers.data!.ownership.map((o, i) => <span key={i}>{timeAgo(o.at)}: {o.text}</span>)}
              </div>
            )}
          </div>
        </div>

        <div className="stack">
          <div className="card card-pad">
            <div className="row between"><h3>Pipeline stage</h3><button className={`btn sm ${l.status === "lost" ? "danger" : "secondary"}`} onClick={() => changeStatus("lost")}>Mark lost</button></div>
            <div className="pipeline" role="group" aria-label="Move lead to stage">
              {STEPS.map((s, i) => (
                <button key={s} onClick={() => changeStatus(s)} className={s === l.status ? (s === "won" ? "won" : "cur") : curIdx > i ? "done" : ""} title={STATUSES[s]}>{STATUSES[s].replace(" scheduled", "")}</button>
              ))}
            </div>
            {["lost", "unreachable"].includes(l.status) && <p className="small muted" style={{ margin: "6px 0 0" }}>Currently <b>{STATUSES[l.status]}</b>. Pick a stage to reopen.</p>}
          </div>

          {canWork && <div className="card">
            <form className="composer" onSubmit={logUpdate}>
              <div className="row between"><h3>Log a call update</h3></div>
              <div className="chips">{OUTCOMES.map((o) => <button type="button" key={o} className="chip" onClick={() => setNote((n) => (n ? n + ". " : "") + o)}>{o}</button>)}</div>
              <textarea rows={3} placeholder="What did the customer say?" value={note} onChange={(e) => setNote(e.target.value)} aria-label="Call notes" />
              <div className="row wrap">
                <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Change status"><option value="">Keep status ({STATUSES[l.status]})</option>{Object.entries(STATUSES).filter(([k]) => k !== l.status).map(([k, v]) => <option key={k} value={k}>→ {v}</option>)}</select>
                <div className="grow" />
                <button className="btn" disabled={busy || (!note.trim() && !status)}><Check size={16} /> Save update</button>
              </div>
            </form>
            <div className="composer" style={{ borderBottom: 0 }}>
              <div className="row between"><h3><BellPlus size={15} style={{ verticalAlign: -2 }} /> Schedule follow-up</h3>
                <select value={fuKind} onChange={(e) => setFuKind(e.target.value)} aria-label="Follow-up type">{Object.entries(FU_KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
              <div className="chips">
                <button className="chip" onClick={() => schedule(inHours(3))}>In 3 hours</button>
                <button className="chip" onClick={() => schedule(inHours(24, 10))}>Tomorrow 10 AM</button>
                <button className="chip" onClick={() => schedule(inHours(72, 10))}>In 3 days</button>
                <button className="chip" onClick={() => schedule(inHours(168, 10))}>Next week</button>
              </div>
              <div className="row"><input type="datetime-local" value={custom} min={toLocalInput(new Date())} onChange={(e) => setCustom(e.target.value)} aria-label="Custom date and time" /><button className="btn secondary" disabled={!custom} onClick={() => schedule(new Date(custom))}><Calendar size={15} /> Set</button></div>
              <span className="muted small">The note above is attached to the reminder.</span>
            </div>
          </div>}
          {!canWork && <div className="card card-pad t2">This lead is waiting to be claimed. Claim it to log calls, send WhatsApp messages and set follow-ups.</div>}

          <div className="card">
            <div className="tabs" role="tablist">
              <button className={tab === "timeline" ? "on" : ""} onClick={() => setTab("timeline")}>Timeline <span className="n">{acts.data?.length ?? 0}</span></button>
              {canWork && <button className={tab === "whatsapp" ? "on" : ""} onClick={() => setTab("whatsapp")}><MessageCircle size={14} /> WhatsApp{l.wa_unread > 0 && <span className="n" style={{ background: "var(--brand)", color: "#fff" }}>{l.wa_unread}</span>}</button>}
              <button className={tab === "recordings" ? "on" : ""} onClick={() => setTab("recordings")}><Mic size={14} /> Recordings <span className="n">{recs.data?.results.length ?? 0}</span></button>
              <button className={tab === "followups" ? "on" : ""} onClick={() => setTab("followups")}><Clock size={14} /> Follow-ups <span className="n">{fus.data?.length ?? 0}</span></button>
              <button className={tab === "shared" ? "on" : ""} onClick={() => setTab("shared")}><FileText size={14} /> Shared <span className="n">{shares.data?.length ?? 0}</span></button>
            </div>
            {tab === "timeline" && (
              <div className="card-pad">
                {acts.loading ? <SkelRows n={4} /> : (acts.data ?? []).length === 0 ? <Empty title="No activity yet" hint="Log your first call above." /> : (
                  <div className="timeline">
                    {(acts.data ?? []).map((a) => (
                      <div className="tl-item" key={a.id}>
                        <span className={`tl-dot ${a.kind}`}>{dot(a.kind)}</span>
                        <div className="who"><b style={{ color: "var(--text)" }}>{a.user_name ?? "System"}</b> · {timeAgo(a.created_at)}</div>
                        <div className="body">{a.body}{a.status_after && <div style={{ marginTop: a.body ? 6 : 0 }}>Status → <StatusBadge status={a.status_after} /></div>}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
            {tab === "whatsapp" && canWork && <Chat leadId={Number(id)} onSent={refresh} />}
            {tab === "recordings" && (recs.data?.results.length ? recs.data.results.map((r) => <RecordingRow key={r.id} r={r} canDelete={canDelete} onDeleted={() => { recs.reload(); acts.reload(); }} />) : <Empty icon={<Mic size={24} />} title="No recordings yet" hint="Calls placed through the app or office line appear here." />)}
            {tab === "followups" && (fus.data?.length ? fus.data.map((f) => (
              <div key={f.id} className={`fu-row ${isOverdue(f.due_at) ? "late" : ""}`}>
                <div className="grow"><b>{fmtDateTime(f.due_at)}</b> <span className="tag">{FU_KINDS[f.kind] ?? f.kind}</span>{isOverdue(f.due_at) && <span className="late-flag"> · overdue</span>}<div className="t2 small">{f.note || FU_KINDS[f.kind] || "Follow-up"}</div></div>
                {canWork && <button className="btn secondary sm" onClick={() => setClosing(f)}><CheckCheck size={14} /> Done</button>}
              </div>
            )) : <Empty icon={<Clock size={24} />} title="No pending follow-ups" hint="Schedule one so this lead doesn't go cold." />)}
            {tab === "shared" && ((shares.data?.length ?? 0) === 0 ? <Empty icon={<FileText size={24} />} title="Nothing shared yet" hint={canShare ? "Use Share brochure to send a tracked link." : undefined} /> : shares.data!.map((sh) => (
              <div key={sh.id} className="fu-row" style={{ opacity: sh.is_active ? 1 : 0.55 }}>
                <FileText size={18} />
                <div className="grow"><b>{sh.title}</b> <span className="muted small">· {sh.project}</span>
                  <div className="t2 small">Sent {timeAgo(sh.created_at)}{sh.shared_by ? ` by ${sh.shared_by}` : ""} · {sh.opened_count ? <span style={{ color: "var(--ok)" }}>opened {sh.opened_count}× (last {timeAgo(sh.last_opened_at!)})</span> : "not opened yet"}</div></div>
                <button className="btn ghost sm" title="Copy link" aria-label="Copy link" onClick={() => navigator.clipboard.writeText(shareUrl(sh.path)).then(() => toast("Link copied"))}><ExternalLink size={14} /></button>
                {canWork && <button className="btn ghost sm" onClick={() => toggleShare(sh)}>{sh.is_active ? "Switch off" : "Switch on"}</button>}
              </div>
            )))}
          </div>
        </div>
      </div>
      {deal && <DealModal onConfirm={deal} onClose={() => setDeal(null)} />}
      {closing && <FollowUpDoneModal fu={{ ...closing, lead_name: l.name }} onClose={() => setClosing(null)} onDone={refresh} />}
      {waOpen && <WhatsAppComposer lead={l} user={user} onClose={() => setWaOpen(false)} onSent={refresh} />}
      {shareOpen && <ShareModal lead={l} user={user} onClose={() => setShareOpen(false)} onDone={refresh} />}
    </>
  );
}
