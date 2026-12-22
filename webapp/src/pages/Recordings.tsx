import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronLeft, ChevronRight, CloudOff, Mic, Pause, Play, ShieldCheck } from "lucide-react";
import { api, can, User } from "../api";
import { DeleteRecordingButton } from "../components";
import { Avatar, Empty, SkelRows, fmtDateTime, fmtDuration, useFetch, useToast } from "../ui";

type Rec = { id: string; lead: number; lead_name: string; lead_phone: string; agent_name: string; started_at: string; duration_seconds: number; consent_announced: boolean; source: string; size_bytes: number };
const SIZE = 12;

function Item({ r, canDelete, onDeleted }: { r: Rec; canDelete: boolean; onDeleted: () => void }) {
  const toast = useToast();
  const [url, setUrl] = useState("");
  const play = () => api<{ url: string }>(`/recordings/${r.id}/url/`).then((d) => setUrl(d.url)).catch((e) => toast(e.message, "err"));
  return (
    <div className="rec">
      <button className="play" onClick={play} disabled={!!url} aria-label="Play recording">{url ? <Pause size={16} /> : <Play size={16} />}</button>
      <Avatar name={r.lead_name} />
      <div className="grow">
        <div><Link to={`/leads/${r.lead}`}><b>{r.lead_name}</b></Link> <span className="muted">· {r.lead_phone}</span></div>
        <div className="t2 small">{fmtDateTime(r.started_at)} · {r.agent_name} · {fmtDuration(r.duration_seconds)} · {(r.size_bytes / 1048576).toFixed(1)} MB</div>
        {url && <audio controls autoPlay src={url} />}
      </div>
      <span className="tag">{r.source === "telephony" ? "Office line" : r.source === "manual" ? "Uploaded" : "App"}</span>
      {!r.consent_announced && <span className="tag" style={{ color: "var(--warn)" }}>No consent flag</span>}
      {canDelete && <DeleteRecordingButton id={r.id} onDone={onDeleted} />}
    </div>
  );
}

export default function Recordings({ user }: { user: User }) {
  const [page, setPage] = useState(1);
  const { data, loading, reload } = useFetch(() => api<{ results: Rec[]; count: number }>(`/recordings/?page=${page}&page_size=${SIZE}`), [page]);
  const health = useFetch(() => api<{ storage_ready: boolean }>("/recordings/health/").catch(() => ({ storage_ready: true })), []);
  const count = data?.count ?? 0;
  return (
    <>
      <div className="page-head"><div><h1>Call library</h1><p>Every recorded call, kept as evidence. Playing a recording is logged.</p></div><span className="tag row"><ShieldCheck size={14} /> Encrypted · access-logged</span></div>
      {health.data && !health.data.storage_ready && (
        <div className="card card-pad" role="alert" style={{ marginBottom: 14, borderColor: "var(--warn)", display: "flex", gap: 12, alignItems: "flex-start" }}>
          <CloudOff size={20} style={{ color: "var(--warn)", flex: "none", marginTop: 2 }} />
          <div>
            <b>Recording storage is not connected</b>
            <p className="t2" style={{ margin: "4px 0 0" }}>Calls recorded on phones cannot be saved yet. Each phone keeps its recordings and uploads them by itself once Amazon S3 is connected{can(user, "integrations.manage") ? <> under <Link to="/integrations">Integrations</Link>.</> : ". Ask an admin to connect it."}</p>
          </div>
        </div>
      )}
      <div className="card">
        {loading ? <SkelRows /> : !data?.results.length ? <Empty icon={<Mic size={24} />} title="No recordings yet" hint="Recordings from the Android app and office-line calls appear here." /> : (
          <>
            {data.results.map((r) => <Item key={r.id} r={r} canDelete={can(user, "records.delete")} onDeleted={reload} />)}
            <div className="pager"><span>{count} recording{count === 1 ? "" : "s"}</span><div className="row"><button className="btn secondary sm" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft size={15} /></button><span>{page}</span><button className="btn secondary sm" disabled={page * SIZE >= count} onClick={() => setPage(page + 1)}><ChevronRight size={15} /></button></div></div>
          </>
        )}
      </div>
    </>
  );
}
