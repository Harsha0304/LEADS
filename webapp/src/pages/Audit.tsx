import { useState } from "react";
import { ChevronLeft, ChevronRight, ShieldCheck } from "lucide-react";
import { api } from "../api";
import { Empty, SkelRows, fmtDateTime, useFetch } from "../ui";

type A = { id: number; user_name: string; action: string; object_type: string; object_id: string; ip: string | null; created_at: string };
const SIZE = 20;
const tone = (a: string) => (a.includes("failed") || a.includes("bad_") ? "st-lost" : a.startsWith("recording") ? "st-contacted" : a.startsWith("auth") ? "st-new" : "st-interested");

export default function Audit() {
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const { data, loading } = useFetch(() => api<{ results: A[]; count: number }>(`/audit/?page=${page}&page_size=${SIZE}&search=${encodeURIComponent(q)}`), [page, q]);
  const count = data?.count ?? 0;
  return (
    <>
      <div className="page-head"><div><h1>Audit log</h1><p>A tamper-resistant record of logins, recording access and changes.</p></div><input placeholder="Search action or user…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} aria-label="Search audit log" /></div>
      <div className="card">
        {loading ? <SkelRows n={10} /> : !data?.results.length ? <Empty icon={<ShieldCheck size={24} />} title="No entries" /> : (
          <>
            <div className="table-wrap"><table className="tbl"><thead><tr><th>When</th><th>User</th><th>Action</th><th className="hide-sm">Object</th><th className="hide-sm">IP</th></tr></thead>
              <tbody>{data.results.map((a) => <tr key={a.id} style={{ cursor: "default" }}><td className="nowrap t2">{fmtDateTime(a.created_at)}</td><td>{a.user_name}</td><td><span className={`badge-st ${tone(a.action)}`}>{a.action}</span></td><td className="hide-sm t2">{a.object_type && `${a.object_type} #${a.object_id.slice(0, 8)}`}</td><td className="hide-sm mono muted">{a.ip ?? "—"}</td></tr>)}</tbody></table></div>
            <div className="pager"><span>{count} entries</span><div className="row"><button className="btn secondary sm" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft size={15} /></button><span>{page}</span><button className="btn secondary sm" disabled={page * SIZE >= count} onClick={() => setPage(page + 1)}><ChevronRight size={15} /></button></div></div>
          </>
        )}
      </div>
    </>
  );
}
