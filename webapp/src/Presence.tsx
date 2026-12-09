import { useEffect, useRef, useState } from "react";
import { Clock3, MapPin, MapPinOff } from "lucide-react";
import { api } from "./api";

type State = { track_location: boolean; worked_today: number; login_at: string | null };
export const fmtHM = (s: number) => `${Math.floor(s / 3600)}h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;

/** Keeps the work session alive (heartbeat) and exposes today's worked time. */
export function usePresence(enabled: boolean) {
  const [st, setSt] = useState<State | null>(null);
  const at = useRef(Date.now());
  const [, force] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    const beat = () => {
      if (document.hidden) return; // tab in background = not actively working
      api<State>("/attendance/heartbeat/", { method: "POST" }).then((d) => { setSt(d); at.current = Date.now(); }).catch(() => {});
    };
    beat();
    const t = setInterval(beat, 60000);
    const tick = setInterval(() => force((n) => n + 1), 30000);
    document.addEventListener("visibilitychange", beat);
    return () => { clearInterval(t); clearInterval(tick); document.removeEventListener("visibilitychange", beat); };
  }, [enabled]);
  const worked = st ? st.worked_today + (document.hidden ? 0 : Math.floor((Date.now() - at.current) / 1000)) : 0;
  return { st, worked };
}

export function ShiftWidget({ worked, since }: { worked: number; since: string | null }) {
  return (
    <div className="shift hide-sm" title={since ? `Signed in at ${new Date(since).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : "Today's working time"}>
      <span className="live-dot" /><Clock3 size={15} /><span>Today <b>{fmtHM(worked)}</b></span>
    </div>
  );
}

/** Location sharing is only active when an admin switched it on for this person, and it is always visible to them. */
export function LocationShare({ active }: { active: boolean }) {
  const [state, setState] = useState<"ask" | "on" | "denied" | "unsupported">("ask");
  const last = useRef(0);
  useEffect(() => {
    if (!active) return;
    if (!navigator.geolocation) { setState("unsupported"); return; }
    const id = navigator.geolocation.watchPosition(
      (p) => {
        setState("on");
        if (Date.now() - last.current < 60000) return;
        last.current = Date.now();
        api("/attendance/location/", { method: "POST", body: { lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy } }).catch(() => {});
      },
      (e) => setState(e.code === 1 ? "denied" : "ask"),
      { enableHighAccuracy: true, maximumAge: 30000, timeout: 30000 },
    );
    return () => navigator.geolocation.clearWatch(id);
  }, [active]);
  if (!active) return null;
  return (
    <div className="consent" role="status">
      {state === "on" ? <MapPin size={16} /> : <MapPinOff size={16} />}
      <span>
        {state === "on" && "Location sharing is on. Your administrator has enabled it for your account while you are signed in."}
        {state === "ask" && "Your administrator has enabled location sharing. Please allow location access in your browser."}
        {state === "denied" && "Location access is blocked. Allow it in your browser's site settings so your administrator can see your field status."}
        {state === "unsupported" && "This device does not support location sharing."}
      </span>
    </div>
  );
}
