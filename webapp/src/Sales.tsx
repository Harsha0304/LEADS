/* Shared pieces for the sales flow: own-WhatsApp composer, brochure sharing, closing a follow-up. */
import { FormEvent, useEffect, useMemo, useState } from "react";
import { CheckCheck, Copy, ExternalLink, FileText, MessageCircle, Send, Share2 } from "lucide-react";
import { api, User } from "./api";
import { Modal, useFetch, useToast } from "./ui";

export type Source = { id: number; name: string; kind: string; token?: string; is_active: boolean; leads: number };
export type Doc = { id: string; project: number; title: string; kind: string; filename: string; content_type: string; size_bytes: number; status: string; is_active: boolean; shares: number };
export type Project = { id: number; name: string; location: string; map_url: string; price_range: string; status: string; description: string; is_active: boolean; documents: Doc[]; leads: number };
export type Share = { id: number; token: string; path: string; title: string; kind: string; project: string; shared_by: string | null; is_active: boolean; opened_count: number; first_opened_at: string | null; last_opened_at: string | null; created_at: string };
export type Quick = { id: number; title: string; body: string; is_active: boolean };

export const FU_KINDS: Record<string, string> = { call: "Call back", site_visit: "Site visit", meeting: "Meeting", whatsapp: "WhatsApp", other: "Other" };
export const OUTCOMES: Record<string, string> = {
  connected: "Spoke to the customer", no_answer: "No answer", interested: "Interested", visit_done: "Site visit done",
  not_interested: "Not interested", rescheduled: "Asked to call later", other: "Other",
};
export const DOC_KINDS: Record<string, string> = { brochure: "Brochure", price_list: "Price list", plan: "Floor / plot plan", layout: "Layout / site map", photo: "Photo", other: "Other" };

export const shareUrl = (path: string) => `${window.location.origin}${path}`;
export const inHours = (h: number, hour?: number) => { const d = new Date(Date.now() + h * 3600e3); if (hour !== undefined) d.setHours(hour, 0, 0, 0); return d; };
export const toLocalInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

/** Fill {name} {first_name} {project} {agent} {agent_phone} {link} in a quick message. */
export function fill(body: string, v: Record<string, string>) {
  return body.replace(/\{(\w+)\}/g, (m, k) => (k in v ? v[k] : m));
}

type LeadLite = { id: number; name: string; project_name?: string | null; interest?: string };

/** WhatsApp from the agent's own phone. The message is logged on the lead first, then WhatsApp opens with it typed in. */
export function WhatsAppComposer({ lead, user, onClose, onSent, initialLink }: { lead: LeadLite; user: User; onClose: () => void; onSent: () => void; initialLink?: string }) {
  const toast = useToast();
  const quick = useFetch(() => api<Quick[]>("/whatsapp/quick-messages/"), []);
  const [text, setText] = useState("");
  const [mode, setMode] = useState<"out" | "in">("out");
  const [busy, setBusy] = useState(false);
  const vars = useMemo(() => ({
    name: lead.name || "there", first_name: (lead.name || "there").split(" ")[0], project: lead.project_name || lead.interest || "our project",
    agent: user.name, agent_phone: user.phone ?? "", link: initialLink ?? "",
  }), [lead, user, initialLink]);
  useEffect(() => { if (initialLink && !text) setText(`Hello ${vars.first_name}, here are the details you asked for: ${initialLink}\n- ${user.name}, CS Promoters`); }, [initialLink]); // eslint-disable-line react-hooks/exhaustive-deps

  async function send(e: FormEvent) {
    e.preventDefault(); if (!text.trim()) return;
    // Open the window first, inside the click, so the browser does not block it as a pop-up.
    const win = mode === "out" ? window.open("", "_blank") : null;
    setBusy(true);
    try {
      const r = await api<{ url?: string }>(`/whatsapp/leads/${lead.id}/personal/`, { method: "POST", body: { text, direction: mode } });
      if (r.url) { if (win) win.location.href = r.url; else window.location.href = r.url; }
      toast(mode === "out" ? "Logged. WhatsApp is opening with your message." : "Reply noted on the lead");
      onSent(); onClose();
    } catch (x: any) { win?.close(); toast(x.message, "err"); } finally { setBusy(false); }
  }
  return (
    <Modal title={mode === "out" ? "WhatsApp from your phone" : "Note the customer's WhatsApp reply"} onClose={onClose}
      footer={<><button className="btn secondary" onClick={onClose}>Cancel</button><button className="btn" form="wa-own" disabled={busy || !text.trim()}>{mode === "out" ? <><Send size={15} /> Open WhatsApp</> : <><CheckCheck size={15} /> Save reply</>}</button></>}>
      <form id="wa-own" onSubmit={send} style={{ display: "grid", gap: 12 }}>
        <div className="seg">
          <button type="button" className={mode === "out" ? "on" : ""} onClick={() => setMode("out")}>Send a message</button>
          <button type="button" className={mode === "in" ? "on" : ""} onClick={() => setMode("in")}>Customer replied</button>
        </div>
        {mode === "out" && (quick.data?.length ?? 0) > 0 && (
          <div className="chips">{quick.data!.map((q) => <button type="button" key={q.id} className="chip" onClick={() => setText(fill(q.body, vars))}>{q.title}</button>)}</div>
        )}
        <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} maxLength={1500} autoFocus
          placeholder={mode === "out" ? "Type the message, or pick a ready-made one above" : "What did the customer write back?"} aria-label="Message" />
        <p className="muted small" style={{ margin: 0 }}>
          {mode === "out"
            ? "Opens WhatsApp on this computer or phone with the message ready. Press send there. It is saved in this lead's history; replies come to your phone, so note important ones with \"Customer replied\"."
            : "Saved on the lead's timeline and WhatsApp history so your manager and team can see the conversation."}
        </p>
      </form>
    </Modal>
  );
}

/** Pick a brochure / price list, create a tracked link, then copy it or send it on WhatsApp. */
export function ShareModal({ lead, user, onClose, onDone }: { lead: LeadLite & { project?: number | null }; user: User; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const projects = useFetch(() => api<Project[]>("/projects/"), []);
  const [pid, setPid] = useState<number | "">(lead.project ?? "");
  const [made, setMade] = useState<Share | null>(null);
  const [wa, setWa] = useState(false);
  useEffect(() => { if (pid === "" && projects.data?.length === 1) setPid(projects.data[0].id); }, [projects.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const proj = projects.data?.find((p) => p.id === pid);
  async function make(doc: Doc) {
    try { setMade(await api<Share>(`/leads/${lead.id}/shares/`, { method: "POST", body: { document: doc.id } })); onDone(); }
    catch (x: any) { toast(x.message, "err"); }
  }
  if (made && wa) return <WhatsAppComposer lead={{ ...lead, project_name: made.project }} user={user} initialLink={shareUrl(made.path)} onClose={onClose} onSent={onDone} />;
  return (
    <Modal title="Share project details" onClose={onClose} footer={<button className="btn secondary" onClick={onClose}>Close</button>}>
      {made ? (
        <div style={{ display: "grid", gap: 12 }}>
          <p style={{ margin: 0 }}>Link for <b>{made.title}</b> ({made.project}) is ready. You will be alerted when the customer opens it.</p>
          <button className="copy mono" onClick={() => navigator.clipboard.writeText(shareUrl(made.path)).then(() => toast("Link copied"))}>{shareUrl(made.path)} <Copy size={13} /></button>
          <div className="row wrap">
            <button className="btn" onClick={() => setWa(true)}><MessageCircle size={15} /> Send on WhatsApp</button>
            <button className="btn secondary" onClick={() => setMade(null)}>Share another</button>
          </div>
        </div>
      ) : (
        <div style={{ display: "grid", gap: 12 }}>
          <label className="field">Project
            <select value={pid} onChange={(e) => setPid(e.target.value ? Number(e.target.value) : "")}>
              <option value="">Choose…</option>{(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}{p.location ? ` · ${p.location}` : ""}</option>)}
            </select>
          </label>
          {projects.data && projects.data.length === 0 && <p className="muted small">No projects yet. A manager adds them, with brochures, under Projects.</p>}
          {proj && (proj.documents.length === 0 ? <p className="muted small">No documents uploaded for {proj.name} yet.</p> : (
            <div style={{ display: "grid", gap: 8 }}>
              {proj.documents.map((d) => (
                <div key={d.id} className="row between doc-row">
                  <span className="row"><FileText size={16} /><span><b>{d.title}</b><div className="muted small">{DOC_KINDS[d.kind]} · {(d.size_bytes / 1048576).toFixed(1)} MB</div></span></span>
                  <button className="btn sm" onClick={() => make(d)}><Share2 size={14} /> Create link</button>
                </div>
              ))}
            </div>
          ))}
          {proj && (proj.price_range || proj.description) && (
            <div className="tag" style={{ display: "block", padding: 10, fontWeight: 400 }}>
              {proj.price_range && <div><b>Price:</b> {proj.price_range}</div>}
              {proj.description && <div style={{ whiteSpace: "pre-wrap" }}>{proj.description}</div>}
              {proj.map_url && <a href={proj.map_url} target="_blank" rel="noreferrer" className="small">Location map <ExternalLink size={11} /></a>}
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

/** Close a follow-up with what happened, and (optionally or by policy) book the next one. */
export function FollowUpDoneModal({ fu, onClose, onDone }: { fu: { id: number; kind: string; lead_name?: string }; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [outcome, setOutcome] = useState("");
  const [note, setNote] = useState("");
  const [next, setNext] = useState("");
  const [nextKind, setNextKind] = useState(fu.kind || "call");
  const [busy, setBusy] = useState(false);
  async function save(e: FormEvent) {
    e.preventDefault(); setBusy(true);
    try {
      await api(`/followups/${fu.id}/`, { method: "PATCH", body: { done: true, outcome, outcome_note: note, ...(next ? { next_due_at: new Date(next).toISOString(), next_kind: nextKind } : {}) } });
      toast(next ? "Done, next follow-up booked" : "Marked done"); onDone(); onClose();
    } catch (x: any) { toast(x.message, "err"); } finally { setBusy(false); }
  }
  const quick = (d: Date) => setNext(toLocalInput(d));
  return (
    <Modal title={`Close follow-up${fu.lead_name ? ` · ${fu.lead_name}` : ""}`} onClose={onClose}
      footer={<><button className="btn secondary" onClick={onClose}>Cancel</button><button className="btn" form="fu-done" disabled={busy}><CheckCheck size={15} /> Mark done</button></>}>
      <form id="fu-done" onSubmit={save} style={{ display: "grid", gap: 12 }}>
        <div className="chips">{Object.entries(OUTCOMES).map(([k, v]) => <button type="button" key={k} className={`chip ${outcome === k ? "on" : ""}`} onClick={() => setOutcome(k)}>{v}</button>)}</div>
        <input placeholder="Short note (optional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
        <div><b className="small">Next follow-up</b>
          <div className="chips" style={{ marginTop: 6 }}>
            <button type="button" className="chip" onClick={() => quick(inHours(3))}>In 3 hours</button>
            <button type="button" className="chip" onClick={() => quick(inHours(24, 10))}>Tomorrow 10 AM</button>
            <button type="button" className="chip" onClick={() => quick(inHours(72, 10))}>In 3 days</button>
            <button type="button" className="chip" onClick={() => quick(inHours(168, 10))}>Next week</button>
          </div>
          <div className="row" style={{ marginTop: 6 }}>
            <input type="datetime-local" value={next} min={toLocalInput(new Date())} onChange={(e) => setNext(e.target.value)} aria-label="Next follow-up time" />
            <select value={nextKind} onChange={(e) => setNextKind(e.target.value)} aria-label="Next follow-up type">{Object.entries(FU_KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
            {next && <button type="button" className="btn ghost sm" onClick={() => setNext("")}>Clear</button>}
          </div>
        </div>
      </form>
    </Modal>
  );
}
