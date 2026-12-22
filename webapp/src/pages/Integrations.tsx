import { FormEvent, ReactNode, useEffect, useState } from "react";
import { BellRing, Check, CheckCircle2, Cloud, Copy, DownloadCloud, Globe, KeyRound, Megaphone, MessageCircle, Phone, PlugZap, Plus, RefreshCw, Search, Shuffle, XCircle } from "lucide-react";
import { api } from "../api";
import { Source } from "../Sales";
import { SkelRows, useFetch, useToast } from "../ui";

type Field = { key: string; label: string; secret: boolean; help: string; set: boolean; source: string; value: string };
type Group = { id: string; title: string; icon: string; fields: Field[]; webhook_url: string; configured: boolean };
type Data = { groups: Group[]; website_sources: { id: number; name: string; token: string }[]; website_url: string };
const ICON: Record<string, ReactNode> = { globe: <Globe size={18} />, message: <MessageCircle size={18} />, megaphone: <Megaphone size={18} />, search: <Search size={18} />, cloud: <Cloud size={18} />, phone: <Phone size={18} /> };
const TESTABLE = ["whatsapp", "meta", "s3"];
const rand = () => Array.from(crypto.getRandomValues(new Uint8Array(20)), (b) => b.toString(16).padStart(2, "0")).join("");
const STEPS: Record<string, string[]> = {
  whatsapp: ["Create a WhatsApp Business account and add your number in Meta Business Manager.", "Create a System User token with whatsapp_business_messaging and paste it below.", "Click Save, then in Meta > WhatsApp > Configuration set the webhook URL below and the same verify token. Subscribe to \"messages\".", "Press Test connection."],
  s3: ["Easiest: on a PC signed in to AWS, run deploy\\setup-aws-s3.ps1. It creates the bucket and the limited IAM user and prints the values to paste below.", "Or by hand: a private S3 bucket (Block all public access = ON, default encryption on) and an IAM user allowed only s3:PutObject and s3:GetObject on recordings/* plus s3:ListBucket on the bucket.", "Paste the bucket, region and keys, Save, then Test connection. It uploads, checks and plays back a tiny test file, so a pass means recordings will really be saved."],
  meta: ["In your Meta app add Webhooks > Page > leadgen and use the webhook URL and verify token below.", "Paste the app secret and a page access token with leads_retrieval and pages_manage_metadata, then Save.", "Press Subscribe page, then Pull full history to bring in every lead already on your forms. After that new leads arrive within seconds, and a pull every 15 minutes catches anything missed.", "Until Meta approves the app, download the leads CSV from Meta and use Leads > Import instead."],
  google: ["Press the shuffle button to make a webhook key, then Save.", "In Google Ads open the campaign's lead form asset > Lead delivery > Webhook integration.", "Paste the webhook URL and the same key there, then press \"Send test data\". The test lead appears in New leads within seconds."],
};

function Card({ g, onSaved }: { g: Group; onSaved: () => void }) {
  const toast = useToast();
  const [vals, setVals] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<{ ok: boolean; message: string } | null>(null);
  useEffect(() => setVals({}), [g]);
  const dirty = Object.values(vals).some((v) => v.trim());

  async function save() {
    setBusy(true);
    try { await api("/admin/integrations/", { method: "PATCH", body: { values: vals } }); toast("Saved securely"); setVals({}); setRes(null); onSaved(); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  }
  async function test() {
    setBusy(true);
    try { setRes(await api("/admin/integrations/test/", { method: "POST", body: { group: g.id } })); }
    catch (e: any) { setRes({ ok: false, message: e.message }); } finally { setBusy(false); }
  }
  async function clear(k: string) {
    if (!confirm("Remove this saved value?")) return;
    await api("/admin/integrations/", { method: "PATCH", body: { values: { [k]: null } } }); toast("Removed"); onSaved();
  }

  return (
    <div className="card card-pad int-card">
      <div className="row between wrap">
        <div className="row"><span className="int-ic">{ICON[g.icon]}</span><h3>{g.title}</h3></div>
        {g.configured ? <span className="tag" style={{ color: "var(--ok)" }}><CheckCircle2 size={13} /> Connected</span> : <span className="tag" style={{ color: "var(--warn)" }}><XCircle size={13} /> Not connected</span>}
      </div>
      {STEPS[g.id] && !g.configured && <ol className="int-steps">{STEPS[g.id].map((s, i) => <li key={i}>{s}</li>)}</ol>}
      {g.webhook_url && (
        <div style={{ marginTop: 10 }}><div className="muted small">Webhook URL (paste into the provider):</div>
          <button className="copy mono" onClick={() => navigator.clipboard.writeText(g.webhook_url).then(() => toast("Copied"))}>{g.webhook_url} <Copy size={13} /></button></div>
      )}
      <div className="int-fields">
        {g.fields.map((f) => (
          <label className="field" key={f.key}>
            <span className="row between"><span>{f.label}</span>
              {f.set && <span className="muted small">{f.source === "env" ? "from server settings" : "saved"}{f.source === "ui" && <> · <button type="button" className="linkbtn" onClick={() => clear(f.key)}>remove</button></>}</span>}</span>
            <div className="row" style={{ gap: 6 }}>
              <input className="grow" type={f.secret ? "password" : "text"} autoComplete="off" spellCheck={false}
                placeholder={f.set ? (f.secret ? `${f.value}  (leave blank to keep)` : f.value) : "Not set"}
                value={vals[f.key] ?? ""} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })} />
              {f.key.endsWith("VERIFY_TOKEN") || f.key.endsWith("WEBHOOK_KEY") || f.key.endsWith("WEBHOOK_SECRET") ? <button type="button" className="btn secondary icon" title="Generate a random value" onClick={() => setVals({ ...vals, [f.key]: rand() })}><Shuffle size={15} /></button> : null}
            </div>
            {f.help && <span className="muted small">{f.help}</span>}
          </label>
        ))}
      </div>
      <div className="row wrap" style={{ marginTop: 14 }}>
        <button className="btn" disabled={busy || !dirty} onClick={save}><Check size={15} /> Save</button>
        {TESTABLE.includes(g.id) && <button className="btn secondary" disabled={busy || dirty} onClick={test} title={dirty ? "Save first" : ""}><PlugZap size={15} /> Test connection</button>}
        {res && <span className={res.ok ? "ok-text" : "err-text"} style={{ flex: 1 }}>{res.ok ? "✓ " : "✗ "}{res.message}</span>}
      </div>
      {g.id === "meta" && g.fields.some((f) => f.key === "META_PAGE_ACCESS_TOKEN" && f.set) && <MetaPull />}
    </div>
  );
}

type PullState = { last_run_at: string | null; last_finished_at: string | null; covered_until: string | null; pending: boolean; error: string;
  stats: { created?: number; existing?: number; skipped?: number; fetched?: number; forms?: number; total_forms?: number; done?: boolean; trigger?: string; full?: boolean } };
const when = (s: string | null) => (s ? new Date(s).toLocaleString() : "never");

/** Pull leads straight from the Meta lead forms: history, and anything the webhook missed. */
function MetaPull() {
  const toast = useToast();
  const st = useFetch(() => api<PullState>("/admin/integrations/meta/sync/"), []);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; message: string } | null>(null);
  async function pull(full: boolean) {
    if (full && !confirm("Pull every lead from all your Meta lead forms? Leads already here are skipped, and older leads arrive without alerting each agent.")) return;
    setBusy(full ? "full" : "sync"); setMsg(null);
    try {
      const r = await api<{ ok: boolean; state: PullState }>("/admin/integrations/meta/sync/", { method: "POST", body: { full } });
      const s = r.state.stats;
      setMsg({ ok: true, message: `${s.created ?? 0} new lead${s.created === 1 ? "" : "s"}, ${s.existing ?? 0} already here, ${s.skipped ?? 0} without a phone number.` + (r.state.pending ? " Not finished yet: press Continue." : "") });
      if (s.created) toast(`${s.created} Meta lead${s.created === 1 ? "" : "s"} brought in`);
    } catch (e: any) { setMsg({ ok: false, message: e.message }); }
    finally { setBusy(""); st.reload(); }
  }
  async function subscribe() {
    setBusy("sub"); setMsg(null);
    try { setMsg(await api("/admin/integrations/meta/subscribe/", { method: "POST" })); }
    catch (e: any) { setMsg({ ok: false, message: e.message }); } finally { setBusy(""); }
  }
  const s = st.data;
  return (
    <div className="meta-pull" style={{ borderTop: "1px solid var(--border)", marginTop: 14, paddingTop: 12 }}>
      <div className="row between wrap"><b>Lead sync</b>
        {s && <span className="muted small">{s.covered_until ? `Complete up to ${when(s.covered_until)}` : "History not pulled yet"} · last run {when(s.last_run_at)}</span>}</div>
      {s?.error && !msg && <div className="err-text small" style={{ marginTop: 6 }}>Last pull failed: {s.error}</div>}
      {s?.stats?.trigger && !s.error && <div className="muted small" style={{ marginTop: 6 }}>
        Last pull ({s.stats.trigger === "auto" ? "automatic" : "by hand"}): {s.stats.created ?? 0} new, {s.stats.existing ?? 0} already here, {s.stats.skipped ?? 0} skipped, {s.stats.forms ?? 0}/{s.stats.total_forms ?? 0} forms read.</div>}
      <div className="row wrap" style={{ marginTop: 10 }}>
        <button className="btn secondary sm" disabled={!!busy} onClick={() => pull(false)}><RefreshCw size={14} /> {busy === "sync" ? "Pulling…" : s?.pending ? "Continue" : "Sync now"}</button>
        <button className="btn secondary sm" disabled={!!busy} onClick={() => pull(true)}><DownloadCloud size={14} /> {busy === "full" ? "Pulling…" : "Pull full history"}</button>
        <button className="btn ghost sm" disabled={!!busy} onClick={subscribe} title="Make the page send new leads to this platform instantly"><BellRing size={14} /> Subscribe page</button>
      </div>
      {msg && <div className={msg.ok ? "ok-text small" : "err-text small"} style={{ marginTop: 8 }}>{msg.ok ? "✓ " : "✗ "}{msg.message}</div>}
    </div>
  );
}


const SNIPPET = (url: string, token: string) => `<!-- CS Promoters lead form: paste into your website. Change the fields' look freely; keep the name="" values. -->
<form id="cs-lead-form">
  <input name="name" placeholder="Your name" required>
  <input name="phone" placeholder="Mobile number" required>
  <input name="email" type="email" placeholder="Email">
  <input name="city" placeholder="City">
  <textarea name="message" placeholder="Message"></textarea>
  <input name="website_hp" style="display:none" tabindex="-1" autocomplete="off">
  <button type="submit">Request a call back</button>
</form>
<script>
document.getElementById("cs-lead-form").addEventListener("submit", async function (e) {
  e.preventDefault();
  var data = Object.fromEntries(new FormData(this));
  new URLSearchParams(location.search).forEach(function (v, k) { if (k.indexOf("utm_") === 0) data[k] = v; });
  var r = await fetch("${url}", { method: "POST", headers: { "Content-Type": "application/json", "X-Source-Token": "${token}" }, body: JSON.stringify(data) });
  this.innerHTML = r.ok ? "<p>Thank you! We will call you shortly.</p>" : "<p>Sorry, please call us instead.</p>";
});
</script>`;

/** Where leads come from: website / ad landing forms (each with its own link and token) and manual sources. */
function LeadSources({ websiteUrl }: { websiteUrl: string }) {
  const toast = useToast();
  const list = useFetch(() => api<Source[]>("/sources/"), []);
  const [name, setName] = useState("");
  const [kind, setKind] = useState("website");
  const [open, setOpen] = useState<number | null>(null);
  const copy = (t: string, msg = "Copied") => navigator.clipboard.writeText(t).then(() => toast(msg));
  async function add(e: FormEvent) {
    e.preventDefault();
    try { await api("/sources/", { method: "POST", body: { name, kind } }); setName(""); list.reload(); toast(kind === "website" ? "Form created. Copy its link below." : "Source added"); }
    catch (x: any) { toast(x.message, "err"); }
  }
  const patch = (s: Source, body: object, msg: string) => api(`/sources/${s.id}/`, { method: "PATCH", body }).then(() => { toast(msg); list.reload(); }).catch((x) => toast(x.message, "err"));
  async function rotate(s: Source) {
    if (!confirm(`Make a new link for "${s.name}"? The old link and any website code using it stop working.`)) return;
    await api(`/sources/${s.id}/new-token/`, { method: "POST" }); toast("New link made"); list.reload();
  }
  const rows = list.data ?? [];
  return (
    <div className="card card-pad int-card" style={{ gridColumn: "1 / -1" }}>
      <div className="row between wrap"><div className="row"><span className="int-ic"><Globe size={18} /></span><h3>Lead forms &amp; sources</h3></div></div>
      <ol className="int-steps">
        <li><b>Ads without a website</b> (Instagram, Facebook, Google): create a form below and use its <b>form link</b> as the ad's website URL. Every enquiry lands in New leads straight away. Add <span className="mono">?utm_campaign=name</span> to the link to see which ad it came from.</li>
        <li><b>Your own website</b>: copy the <b>website code</b> into the page, or have your web developer post to the URL with the token.</li>
        <li><b>Facebook / Instagram instant forms</b>: connect Meta Lead Ads above. New leads arrive within seconds and <b>Pull full history</b> brings in every lead already on your forms. Until the Meta connection is approved, download the leads CSV from Meta and use <b>Leads → Import</b>.</li>
      </ol>
      <form className="row wrap" onSubmit={add} style={{ margin: "10px 0" }}>
        <input placeholder={kind === "website" ? "Form name, e.g. Instagram – Green Meadows" : "Source name, e.g. Newspaper ad"} value={name} onChange={(e) => setName(e.target.value)} required style={{ minWidth: 260 }} />
        <select value={kind} onChange={(e) => setKind(e.target.value)}><option value="website">Online form (link + website code)</option><option value="manual">Offline source (for adding leads by hand)</option></select>
        <button className="btn secondary sm"><Plus size={14} /> Add</button>
      </form>
      {!list.data ? <SkelRows n={3} /> : rows.map((s) => {
        const formUrl = s.token ? `${window.location.origin}/f/${s.token}` : "";
        return (
          <div key={s.id} style={{ borderTop: "1px solid var(--border)", padding: "10px 0", opacity: s.is_active ? 1 : 0.55 }}>
            <div className="row between wrap">
              <span><b>{s.name}</b> <span className="muted small">· {s.kind === "website" ? "online form" : s.kind === "manual" ? "offline" : s.kind === "meta" ? "Meta" : "Google"} · {s.leads} lead{s.leads === 1 ? "" : "s"}</span></span>
              <span className="row" style={{ gap: 6 }}>
                {s.kind === "website" && s.is_active && <>
                  <button className="btn secondary sm" onClick={() => copy(formUrl, "Form link copied")}><Copy size={13} /> Form link</button>
                  <a className="btn ghost sm" href={formUrl} target="_blank" rel="noreferrer">Open</a>
                  <button className="btn ghost sm" onClick={() => setOpen(open === s.id ? null : s.id)}>Website code</button>
                </>}
                {(s.kind === "website" || s.kind === "manual") && <button className="btn ghost sm" onClick={() => patch(s, { is_active: !s.is_active }, s.is_active ? "Switched off" : "Switched on")}>{s.is_active ? "Switch off" : "Switch on"}</button>}
              </span>
            </div>
            {open === s.id && s.token && (
              <div style={{ marginTop: 8 }}>
                <textarea readOnly rows={8} className="mono" style={{ width: "100%", fontSize: 11 }} value={SNIPPET(websiteUrl, s.token)} onFocus={(e) => e.target.select()} />
                <div className="row wrap"><button className="btn secondary sm" onClick={() => copy(SNIPPET(websiteUrl, s.token!), "Code copied")}><Copy size={13} /> Copy code</button>
                  <button className="btn ghost sm" onClick={() => rotate(s)}><Shuffle size={13} /> New link (if spammed)</button></div>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

export default function Integrations() {
  const d = useFetch(() => api<Data>("/admin/integrations/"), []);
  const toast = useToast();
  if (!d.data) return <SkelRows n={8} />;
  return (
    <>
      <div className="page-head"><div><h1>Integrations</h1><p>Connect WhatsApp, S3 and your ad accounts here. Keys are encrypted, never shown again, and every change is logged.</p></div>
        <span className="tag"><KeyRound size={13} /> Admin only</span></div>
      <div className="int-grid">
        {d.data.groups.map((g) => <Card key={g.id} g={g} onSaved={d.reload} />)}
        <LeadSources websiteUrl={d.data.website_url} />
      </div>
    </>
  );
}
