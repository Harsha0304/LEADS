/* The enquiry form customers reach from an ad: https://<site>/f/<token>. No sign-in. */
import { FormEvent, useEffect, useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { publicApi } from "../api";

type Info = { name: string; projects: { id: number; name: string; location: string }[] };

export default function PublicForm({ token }: { token: string }) {
  const [info, setInfo] = useState<Info | null>(null);
  const [gone, setGone] = useState("");
  const [f, setF] = useState({ name: "", phone: "", email: "", city: "", project: "", budget: "", message: "", consent: false, website_hp: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState(false);
  useEffect(() => {
    document.title = "Enquire · CS Promoters";
    publicApi<Info>(`/forms/${encodeURIComponent(token)}/`).then(setInfo).catch((e) => setGone(e.message));
  }, [token]);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault(); setErr("");
    if ((f.phone.match(/\d/g) ?? []).length < 10) { setErr("Please enter a valid 10-digit mobile number."); return; }
    setBusy(true);
    const utm = Object.fromEntries([...new URLSearchParams(window.location.search)].filter(([k]) => k.startsWith("utm_") || k === "fbclid" || k === "gclid"));
    try { await publicApi(`/forms/${encodeURIComponent(token)}/`, { ...f, consent: f.consent ? "1" : "", ...utm }); setDone(true); }
    catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  }

  return (
    <div className="pf-wrap">
      <div className="pf-card">
        <div className="brand" style={{ marginBottom: 18 }}><div className="brand-mark">CS</div><div><b>CS Promoters</b><span>{info?.name ?? "Enquiry"}</span></div></div>
        {gone ? <p>{gone}</p> : done ? (
          <div style={{ textAlign: "center", padding: "20px 0" }}>
            <CheckCircle2 size={42} style={{ color: "var(--ok)" }} />
            <h2 style={{ margin: "10px 0 6px" }}>Thank you{f.name ? `, ${f.name.split(" ")[0]}` : ""}!</h2>
            <p className="t2">Our team will call you shortly{f.project && info ? ` about ${info.projects.find((p) => String(p.id) === f.project)?.name}` : ""}.</p>
          </div>
        ) : !info ? <div className="skel" style={{ height: 240 }} /> : (
          <form onSubmit={submit} style={{ display: "grid", gap: 14 }}>
            <h2 style={{ margin: 0 }}>Get details &amp; a call back</h2>
            <label className="field">Your name *<input value={f.name} onChange={set("name")} required autoComplete="name" /></label>
            <label className="field">Mobile number *<input value={f.phone} onChange={set("phone")} required inputMode="tel" autoComplete="tel" placeholder="98765 43210" /></label>
            {info.projects.length > 0 && (
              <label className="field">Interested in<select value={f.project} onChange={set("project")}><option value="">Any project</option>{info.projects.map((p) => <option key={p.id} value={p.id}>{p.name}{p.location ? ` · ${p.location}` : ""}</option>)}</select></label>
            )}
            <div className="form-2"><label className="field">City<input value={f.city} onChange={set("city")} autoComplete="address-level2" /></label><label className="field">Budget<input value={f.budget} onChange={set("budget")} placeholder="e.g. 25 L" /></label></div>
            <label className="field">Email<input type="email" value={f.email} onChange={set("email")} autoComplete="email" /></label>
            <label className="field">Message<textarea rows={2} value={f.message} onChange={set("message")} /></label>
            <input className="pf-hp" tabIndex={-1} autoComplete="off" value={f.website_hp} onChange={set("website_hp")} aria-hidden="true" />
            <label className="row small" style={{ gap: 8, alignItems: "flex-start" }}><input type="checkbox" checked={f.consent} onChange={set("consent")} required style={{ marginTop: 3 }} />
              <span>I agree to be contacted by CS Promoters by phone, SMS or WhatsApp about this enquiry.</span></label>
            {err && <p className="err-text" style={{ margin: 0 }}>{err}</p>}
            <button className="btn" disabled={busy}>{busy ? "Sending…" : "Request a call back"}</button>
          </form>
        )}
      </div>
    </div>
  );
}
