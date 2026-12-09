import { FormEvent, KeyboardEvent, useEffect, useState } from "react";
import { ArrowRight, BellRing, Eye, EyeOff, Fingerprint, Loader2, Lock, Mail, MessageCircle, ShieldCheck, Sparkles, Trophy, TriangleAlert } from "lucide-react";
import { login, User } from "../api";
import { useCountUp } from "../ui";

function Stat({ to, suffix = "", label }: { to: number; suffix?: string; label: string }) {
  const v = useCountUp(to, 1600);
  return <div><b>{v.toLocaleString("en-IN")}{suffix}</b><span>{label}</span></div>;
}

const FEED = [
  { icon: <BellRing size={15} />, t: "New lead — Meta Lead Ads", s: "Prestige Villas · Chennai", c: "#f59e0b" },
  { icon: <MessageCircle size={15} />, t: "Welcome WhatsApp sent", s: "Delivered in 2 seconds", c: "#22c55e" },
  { icon: <Trophy size={15} />, t: "Deal won · ₹64.5 L", s: "Arjun closed the booking", c: "#a78bfa" },
];

export default function Login({ onLogin }: { onLogin: (u: User) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [caps, setCaps] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [shake, setShake] = useState(0);
  const [tick, setTick] = useState(0);
  useEffect(() => { const t = setInterval(() => setTick((n) => n + 1), 3200); return () => clearInterval(t); }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr("");
    try { onLogin(await login(email, password)); }
    catch (x: any) { setErr(x.message || "Sign in failed"); setShake((n) => n + 1); }
    finally { setBusy(false); }
  }
  const keys = (e: KeyboardEvent) => setCaps(e.getModifierState?.("CapsLock") ?? false);

  return (
    <div className="lx">
      <div className="lx-bg" aria-hidden><i className="b1" /><i className="b2" /><i className="b3" /><div className="grid" /></div>

      <section className="lx-hero">
        <div className="lx-brand"><div className="brand-mark">CS</div><div><b>CS Promoters</b><span>Leads Platform</span></div></div>

        <div className="lx-copy">
          <span className="lx-chip"><Sparkles size={13} /> Built for real-estate sales teams</span>
          <h1>Turn every ad click into a <em>site visit</em>.</h1>
          <p>Leads from Meta, Google and your website land here instantly, reach the right person in seconds, and every conversation stays on record.</p>
          <div className="lx-stats">
            <Stat to={5} suffix=" sec" label="lead to welcome message" />
            <Stat to={100} suffix="%" label="calls on record" />
            <Stat to={24} suffix="/7" label="automations running" />
          </div>
        </div>

        <div className="lx-feed" aria-hidden>
          {FEED.map((f, i) => {
            const pos = (i - (tick % FEED.length) + FEED.length) % FEED.length;
            return (
              <div key={i} className="lx-card" style={{ transform: `translateY(${pos * 14}px) scale(${1 - pos * 0.045})`, opacity: pos === 0 ? 1 : pos === 1 ? 0.7 : 0.4, zIndex: 3 - pos }}>
                <span className="ic" style={{ background: f.c + "26", color: f.c }}>{f.icon}</span>
                <div><b>{f.t}</b><span>{f.s}</span></div>
              </div>
            );
          })}
        </div>
        <small className="lx-foot"><ShieldCheck size={13} /> Encrypted · Role-based access · Full audit trail</small>
      </section>

      <section className="lx-panel">
        <form key={shake} className={`lx-form ${shake ? "shake" : ""}`} onSubmit={submit}>
          <div className="lx-lock"><Fingerprint size={26} /></div>
          <div><h2>Welcome back</h2><p>Sign in to your workspace</p></div>

          <label className="lx-field">
            <Mail size={17} />
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" placeholder=" " required autoFocus />
            <span>Work email</span>
          </label>
          <label className="lx-field">
            <Lock size={17} />
            <input type={show ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} onKeyUp={keys} onKeyDown={keys} autoComplete="current-password" placeholder=" " required />
            <span>Password</span>
            <button type="button" className="eye" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"} tabIndex={-1}>{show ? <EyeOff size={17} /> : <Eye size={17} />}</button>
          </label>
          {caps && <p className="lx-warn"><TriangleAlert size={14} /> Caps Lock is on</p>}
          {err && <p className="lx-err" role="alert"><TriangleAlert size={14} /> {err}</p>}

          <button className="lx-btn" disabled={busy}>
            {busy ? <><Loader2 size={18} className="spin" /> Signing you in…</> : <>Sign in <ArrowRight size={18} /></>}
          </button>
          <p className="lx-note"><ShieldCheck size={13} /> Protected sign-in. Repeated failures lock the account temporarily.</p>
        </form>
        <small className="lx-copy-r">© CS Promoters · Authorised users only</small>
      </section>
    </div>
  );
}
