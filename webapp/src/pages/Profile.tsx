import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { BookOpen, ChevronDown, GraduationCap, KeyRound, LogOut, Play, Search } from "lucide-react";
import { api, User } from "../api";
import { Avatar, Empty, useToast } from "../ui";
import { FEATURES, ROLE_BLURB } from "../guide";

/** Account details, the tutorial launcher, change-password and a searchable guide to every feature the person can use. */
export default function Profile({ user, onTour, onSignOut }: { user: User; onTour: () => void; onSignOut: () => void }) {
  const toast = useToast();
  const [q, setQ] = useState("");
  const [f, setF] = useState({ old: "", next: "", again: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const s = q.trim().toLowerCase();
  const shown = FEATURES.filter((x) => x.show(user)).filter((x) => !s || `${x.title(user)} ${x.what(user)} ${x.todo(user).join(" ")}`.toLowerCase().includes(s));

  async function changePassword(e: FormEvent) {
    e.preventDefault(); setErr("");
    if (f.next.length < 12) return setErr("Use at least 12 characters for the new password.");
    if (f.next !== f.again) return setErr("The two new passwords don't match.");
    setBusy(true);
    try {
      await api("/auth/change-password/", { method: "POST", body: { old_password: f.old, new_password: f.next } });
      toast("Password changed"); setF({ old: "", next: "", again: "" });
    } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  }

  return (
    <>
      <div className="page-head"><div><h1>My profile</h1><p>Your account, the tutorial and your password.</p></div></div>
      <div className="profile-grid">
        <div className="stack">
          <div className="card card-pad">
            <div className="row" style={{ gap: 14, alignItems: "flex-start" }}>
              <Avatar name={user.name} size="lg" />
              <div className="grow"><h2>{user.name}</h2><div className="muted" style={{ overflowWrap: "anywhere" }}>{user.email}</div><div style={{ marginTop: 8 }}><span className="tag" style={{ textTransform: "capitalize" }}>{user.role}</span></div></div>
            </div>
            <p className="t2" style={{ margin: "14px 0 0" }}>{ROLE_BLURB[user.role]}</p>
            {user.phone && <dl className="kv" style={{ margin: "14px 0 0" }}><dt>Phone</dt><dd className="mono">{user.phone}</dd></dl>}
            <div style={{ marginTop: 16 }}><button className="btn secondary" onClick={onSignOut}><LogOut size={15} /> Sign out</button></div>
          </div>

          <div className="card card-pad">
            <div className="row" style={{ gap: 12, alignItems: "flex-start" }}>
              <span className="tour-ic" aria-hidden><GraduationCap size={18} /></span>
              <div><h3>Tutorial</h3><p className="t2" style={{ margin: "4px 0 0" }}>A guided tour that highlights each part of the platform for your role and explains what to do next. It starts by itself the first time you sign in on a device.</p></div>
            </div>
            <button className="btn" style={{ marginTop: 14 }} onClick={onTour}><Play size={15} /> Start the tutorial</button>
          </div>

          <form className="card card-pad" onSubmit={changePassword} style={{ display: "grid", gap: 12 }}>
            <div className="row" style={{ gap: 12, alignItems: "flex-start" }}>
              <span className="tour-ic" aria-hidden><KeyRound size={18} /></span>
              <div><h3>Change password</h3><p className="t2" style={{ margin: "4px 0 0" }}>Use at least 12 characters. Pick something you don't use anywhere else.</p></div>
            </div>
            <label className="field">Current password<input type="password" autoComplete="current-password" value={f.old} onChange={(e) => setF({ ...f, old: e.target.value })} required /></label>
            <label className="field">New password<input type="password" autoComplete="new-password" minLength={12} value={f.next} onChange={(e) => setF({ ...f, next: e.target.value })} required /></label>
            <label className="field">New password again<input type="password" autoComplete="new-password" minLength={12} value={f.again} onChange={(e) => setF({ ...f, again: e.target.value })} required /></label>
            {err && <p className="err-text" role="alert">{err}</p>}
            <div><button className="btn" disabled={busy || !f.old || !f.next || !f.again}>{busy ? "Saving…" : "Change password"}</button></div>
          </form>
        </div>

        <div className="card">
          <div className="card-head" style={{ paddingBottom: 12 }}>
            <div><h3><BookOpen size={15} style={{ verticalAlign: -2 }} /> Feature guide</h3><div className="muted small" style={{ marginTop: 2 }}>What each part does and what to do there. Only features your role can use are listed.</div></div>
          </div>
          <div className="search" style={{ maxWidth: "none", margin: "0 20px 12px" }}>
            <Search size={16} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search the guide, e.g. reassign, follow-up, WhatsApp" aria-label="Search the feature guide" />
          </div>
          {shown.length === 0 ? <Empty title="Nothing matches" hint="Try a different word." /> : shown.map((x) => (
            <details className="guide-item" key={x.id} open={s ? true : undefined}>
              <summary><span className="gi">{x.icon}</span>{x.title(user)}<ChevronDown size={16} className="chev" /></summary>
              <div className="gb">
                <p>{x.what(user)}</p>
                <ul>{x.todo(user).map((t) => <li key={t}>{t}</li>)}</ul>
                <Link className="btn secondary sm" to={x.to}>Open {x.title(user)}</Link>
              </div>
            </details>
          ))}
        </div>
      </div>
    </>
  );
}
