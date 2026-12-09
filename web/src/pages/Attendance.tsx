import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Clock3, ExternalLink, MapPin, MapPinOff, Radio, ShieldCheck } from "lucide-react";
import { api } from "../api";
import { Avatar, Empty, SkelRows, timeAgo, useFetch, useToast } from "../ui";
import { fmtHM } from "../Presence";

type Live = { id: number; name: string; role: string; online: boolean; since: string | null; last_seen: string | null; worked_today: number; track_location: boolean; location?: { lat: number; lng: number; accuracy: number | null; at: string } | null };
type Rep = { id: number; name: string; role: string; days_present: number; total_seconds: number; avg_seconds: number; days: { date: string; first_in: string; last_out: string; seconds: number; sessions: number }[] };
type Trail = { user: { id: number; name: string }; date: string; points: { lat: number; lng: number; accuracy: number | null; at: string }[] };
const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const ymd = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function Switch({ on, set }: { on: boolean; set: (v: boolean) => void }) {
  return <button type="button" role="switch" aria-checked={on} className={`switch ${on ? "on" : ""}`} onClick={() => set(!on)}><span /></button>;
}

function MapView({ pts }: { pts: Trail["points"] }) {
  if (!pts.length) return <Empty icon={<MapPinOff size={24} />} title="No location points for this day" hint="Points are recorded about once a minute while the person is signed in and location sharing is on." />;
  const lats = pts.map((p) => p.lat), lngs = pts.map((p) => p.lng);
  const pad = 0.004;
  const bbox = [Math.min(...lngs) - pad, Math.min(...lats) - pad, Math.max(...lngs) + pad, Math.max(...lats) + pad].join(",");
  const last = pts[pts.length - 1];
  const route = `https://www.google.com/maps/dir/${pts.slice(-20).map((p) => `${p.lat},${p.lng}`).join("/")}`;
  return (
    <div style={{ display: "grid", gap: 12 }}>
      <iframe className="map-frame" title="Map" loading="lazy" referrerPolicy="no-referrer"
        src={`https://www.openstreetmap.org/export/embed.html?bbox=${bbox}&layer=mapnik&marker=${last.lat},${last.lng}`} />
      <div className="row between wrap"><span className="muted small">Marker = latest position · {pts.length} points</span><a className="btn secondary sm" href={route} target="_blank" rel="noreferrer noopener"><ExternalLink size={14} /> Open route in Maps</a></div>
      <div className="table-wrap" style={{ maxHeight: 220, overflow: "auto" }}><table className="tbl"><thead><tr><th>Time</th><th>Position</th><th>Accuracy</th></tr></thead>
        <tbody>{[...pts].reverse().map((p, i) => <tr key={i} style={{ cursor: "default" }}><td>{time(p.at)}</td><td className="mono">{p.lat.toFixed(5)}, {p.lng.toFixed(5)}</td><td className="muted">{p.accuracy ? `±${Math.round(p.accuracy)} m` : "—"}</td></tr>)}</tbody></table></div>
    </div>
  );
}

export default function Attendance({ canTrail, canManage }: { canTrail: boolean; canManage: boolean }) {
  const isAdmin = canTrail;
  const toast = useToast();
  const [tab, setTab] = useState<"live" | "hours" | "location">("live");
  const [days, setDays] = useState(7);
  const [open, setOpen] = useState<number | null>(null);
  const [who, setWho] = useState<number | "">("");
  const [date, setDate] = useState(ymd(new Date()));
  const live = useFetch(() => api<{ results: Live[]; online: number }>("/attendance/live/"), []);
  const rep = useFetch(() => api<{ results: Rep[] }>(`/attendance/report/?from=${ymd(new Date(Date.now() - (days - 1) * 864e5))}&to=${ymd(new Date())}`), [days]);
  const trail = useFetch(() => (who ? api<Trail>(`/attendance/trail/${who}/?date=${date}`) : Promise.resolve(null)), [who, date]);
  useEffect(() => { const t = setInterval(live.reload, 20000); return () => clearInterval(t); }, [live.reload]);

  const rows = live.data?.results ?? [];
  const tracked = rows.filter((r) => r.track_location);
  const toggle = (u: Live, v: boolean) =>
    api(`/auth/users/${u.id}/`, { method: "PATCH", body: { track_location: v } })
      .then(() => { toast(v ? `Location tracking enabled for ${u.name}. They will see a notice.` : `Tracking stopped for ${u.name}`); live.reload(); })
      .catch((e) => toast(e.message, "err"));
  const maxS = Math.max(1, ...(rep.data?.results ?? []).map((r) => r.total_seconds));

  return (
    <>
      <div className="page-head"><div><h1>Attendance</h1><p>Sign-in and sign-out times, hours worked, and (when enabled) field location.</p></div>
        <div className="row"><span className="live-dot" /><b>{live.data?.online ?? 0}</b><span className="muted">online now</span></div></div>
      <div className="card">
        <div className="tabs">
          <button className={tab === "live" ? "on" : ""} onClick={() => setTab("live")}><Radio size={14} /> Live</button>
          <button className={tab === "hours" ? "on" : ""} onClick={() => setTab("hours")}><Clock3 size={14} /> Hours worked</button>
          {isAdmin && <button className={tab === "location" ? "on" : ""} onClick={() => setTab("location")}><MapPin size={14} /> Location</button>}
        </div>

        {tab === "live" && (!live.data ? <SkelRows n={4} /> : rows.length === 0 ? <Empty title="No team members yet" /> : (
          <div className="card-pad att-grid">
            {rows.map((u) => (
              <div key={u.id} className="card card-pad att-card">
                <div className="row"><Avatar name={u.name} /><div className="grow"><b>{u.name}</b><div className="muted small" style={{ textTransform: "capitalize" }}>{u.role}</div></div>
                  <span className={`live-dot ${u.online ? "" : "off"}`} title={u.online ? "Online" : "Offline"} /></div>
                <div className="small t2">{u.online ? <>Signed in {u.since && time(u.since)}</> : <>Last seen {u.last_seen ? timeAgo(u.last_seen) : "never"}</>}</div>
                <div><div className="row between small"><span className="muted">Today</span><b>{fmtHM(u.worked_today)}</b></div><div className="hours-bar"><i style={{ width: `${Math.min(100, (u.worked_today / (8 * 3600)) * 100)}%` }} /></div></div>
                {canManage && <div className="row between" style={{ borderTop: "1px solid var(--border)", paddingTop: 10 }}>
                  <span className="small"><MapPin size={13} style={{ verticalAlign: -2 }} /> Track location</span><Switch on={u.track_location} set={(v) => toggle(u, v)} /></div>}
                {isAdmin && u.track_location && (u.location ? <button className="btn secondary sm" onClick={() => { setWho(u.id); setTab("location"); }}>Seen {timeAgo(u.location.at)} · View map</button> : <span className="muted small">Waiting for first location…</span>)}
              </div>
            ))}
          </div>
        ))}

        {tab === "hours" && (
          <>
            <div className="row" style={{ padding: 14 }}><div className="seg">{[7, 14, 30].map((n) => <button key={n} className={days === n ? "on" : ""} onClick={() => setDays(n)}>{n} days</button>)}</div></div>
            {!rep.data ? <SkelRows n={5} /> : (
              <div className="table-wrap"><table className="tbl">
                <thead><tr><th /><th>Person</th><th>Days present</th><th>Total hours</th><th>Avg / day</th><th style={{ width: "26%" }} /></tr></thead>
                <tbody>{rep.data.results.map((r) => (
                  <>
                    <tr key={r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>
                      <td>{open === r.id ? <ChevronDown size={16} /> : <ChevronRight size={16} />}</td>
                      <td><div className="person"><Avatar name={r.name} /><div><b>{r.name}</b></div></div></td>
                      <td className="mono">{r.days_present}</td><td className="mono"><b>{fmtHM(r.total_seconds)}</b></td><td className="mono">{fmtHM(r.avg_seconds)}</td>
                      <td><div className="hours-bar"><i style={{ width: `${(r.total_seconds / maxS) * 100}%` }} /></div></td>
                    </tr>
                    {open === r.id && <tr key={`${r.id}-d`} style={{ cursor: "default" }}><td /><td colSpan={5} style={{ background: "var(--bg)" }}>
                      {r.days.length === 0 ? <span className="muted small">No sessions in this period.</span> : (
                        <table className="tbl" style={{ background: "transparent" }}><thead><tr><th>Date</th><th>First sign-in</th><th>Last sign-out</th><th>Worked</th><th>Sessions</th></tr></thead>
                          <tbody>{r.days.map((d) => <tr key={d.date} style={{ cursor: "default" }}><td>{new Date(d.date).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}</td><td>{time(d.first_in)}</td><td>{time(d.last_out)}</td><td className="mono"><b>{fmtHM(d.seconds)}</b></td><td className="mono">{d.sessions}</td></tr>)}</tbody></table>)}
                    </td></tr>}
                  </>
                ))}</tbody>
              </table></div>
            )}
            <p className="muted small" style={{ padding: "10px 16px" }}>Time is counted while the platform is open and active. A closed browser stops the clock at the last heartbeat.</p>
          </>
        )}

        {tab === "location" && isAdmin && (
          <div className="card-pad" style={{ display: "grid", gap: 14 }}>
            <div className="row wrap">
              <select value={who} onChange={(e) => setWho(e.target.value ? Number(e.target.value) : "")} aria-label="Person"><option value="">Choose a tracked person…</option>{tracked.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select>
              <input type="date" value={date} max={ymd(new Date())} onChange={(e) => setDate(e.target.value)} aria-label="Date" />
            </div>
            <p className="muted small" style={{ margin: 0 }}><ShieldCheck size={13} style={{ verticalAlign: -2 }} /> Only people you switched tracking on for appear here. They see a notice while sharing, and every time you open a trail it is written to the audit log.</p>
            {tracked.length === 0 && <Empty icon={<MapPinOff size={24} />} title="Tracking is off for everyone" hint="Turn it on per person from the Live tab." />}
            {who && (trail.loading ? <SkelRows n={3} /> : trail.data && <MapView pts={trail.data.points} />)}
          </div>
        )}
      </div>
    </>
  );
}
