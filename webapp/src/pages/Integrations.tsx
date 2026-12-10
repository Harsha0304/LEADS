import { ReactNode, useEffect, useState } from "react";
import { Check, CheckCircle2, Cloud, Copy, Globe, KeyRound, Megaphone, MessageCircle, Phone, PlugZap, Search, Shuffle, XCircle } from "lucide-react";
import { api } from "../api";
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
  meta: ["In your Meta app add Webhooks > Page > leadgen and use the webhook URL and verify token below.", "Paste the app secret and a page access token with leads_retrieval."],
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
        <div className="card card-pad int-card">
          <div className="row"><span className="int-ic"><Globe size={18} /></span><h3>Website / landing page forms</h3></div>
          <p className="muted small">POST each form submission to this URL with the source token in an <span className="mono">X-Source-Token</span> header.</p>
          <button className="copy mono" onClick={() => navigator.clipboard.writeText(d.data!.website_url).then(() => toast("Copied"))}>{d.data.website_url} <Copy size={13} /></button>
          {d.data.website_sources.map((s) => (
            <div key={s.id} className="row between" style={{ marginTop: 10 }}><span>{s.name}</span>
              <button className="copy mono" onClick={() => navigator.clipboard.writeText(s.token).then(() => toast("Token copied"))}>{s.token.slice(0, 8)}… <Copy size={13} /></button></div>
          ))}
        </div>
      </div>
    </>
  );
}
