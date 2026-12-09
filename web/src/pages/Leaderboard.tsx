import { useState } from "react";
import { Crown, Medal, Timer, Trophy } from "lucide-react";
import { api } from "../api";
import { Avatar, Empty, SkelRows, useFetch } from "../ui";
import { inr } from "../components";

type Row = { rank: number; id: number; name: string; wins: number; site_visits: number; assigned: number; win_rate: number; avg_response_min: number | null; revenue?: number; incentive?: number; me: boolean };
const RANGES: [string, number][] = [["This week", 7], ["30 days", 30], ["90 days", 90]];
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export default function Leaderboard() {
  const [days, setDays] = useState(30);
  const d = useFetch(() => api<{ results: Row[] }>(`/reports/leaderboard/?from=${iso(new Date(Date.now() - (days - 1) * 864e5))}&to=${iso(new Date())}`), [days]);
  const rows = d.data?.results ?? [];
  const podium = rows.slice(0, 3);
  const maxWins = Math.max(1, ...rows.map((r) => r.wins));
  const medal = ["#d4a017", "#9aa4b2", "#b87333"];

  return (
    <>
      <div className="page-head">
        <div><h1>Leaderboard</h1><p>Ranked by deals won, then site visits. Updated live.</p></div>
        <div className="seg">{RANGES.map(([l, n]) => <button key={n} className={days === n ? "on" : ""} onClick={() => setDays(n)}>{l}</button>)}</div>
      </div>
      {d.loading && !d.data ? <div className="card"><SkelRows n={5} /></div> : rows.length === 0 ? <div className="card"><Empty icon={<Trophy size={24} />} title="No activity in this period" /></div> : (
        <>
          <div className="podium">
            {podium.map((r, i) => (
              <div key={r.id} className={`card card-pad pod ${r.me ? "me" : ""}`}>
                <div className="pod-medal" style={{ color: medal[i] }}>{i === 0 ? <Crown size={26} /> : <Medal size={24} />}<b>#{r.rank}</b></div>
                <Avatar name={r.name} size="lg" />
                <h3>{r.name}{r.me && " (you)"}</h3>
                <div className="pod-stat"><b>{r.wins}</b><span>deals won</span></div>
                <div className="muted small">{r.site_visits} site visits · {r.win_rate}% conversion</div>
                {r.incentive !== undefined && <div className="pod-inc">Incentive {inr(r.incentive)}</div>}
              </div>
            ))}
          </div>
          <div className="card" style={{ marginTop: 18 }}>
            <div className="table-wrap"><table className="tbl">
              <thead><tr><th>#</th><th>Agent</th><th>Won</th><th className="hide-sm">Site visits</th><th className="hide-sm">Leads</th><th>Conversion</th><th className="hide-sm"><Timer size={13} style={{ verticalAlign: -2 }} /> Avg response</th><th>Incentive</th></tr></thead>
              <tbody>{rows.map((r) => (
                <tr key={r.id} style={{ cursor: "default", background: r.me ? "var(--brand-soft)" : undefined }}>
                  <td className="mono">{r.rank}</td>
                  <td><div className="person"><Avatar name={r.name} /><div><b>{r.name}{r.me && " (you)"}</b></div></div></td>
                  <td><div className="bar-cell"><div className="bar" style={{ width: `${(r.wins / maxWins) * 100}%` }} /><b>{r.wins}</b></div></td>
                  <td className="hide-sm mono">{r.site_visits}</td><td className="hide-sm mono">{r.assigned}</td>
                  <td className="mono">{r.win_rate}%</td>
                  <td className="hide-sm mono">{r.avg_response_min === null ? "—" : `${r.avg_response_min} min`}</td>
                  <td className="mono">{r.incentive !== undefined ? inr(r.incentive) : <span className="muted">private</span>}</td>
                </tr>))}</tbody>
            </table></div>
          </div>
        </>
      )}
    </>
  );
}
