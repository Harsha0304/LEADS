import { useId, useState } from "react";

/** Smooth area chart with hover tooltip. */
export function AreaChart({ data, height = 190 }: { data: { date: string; count: number }[]; height?: number }) {
  const id = useId();
  const [hover, setHover] = useState<number | null>(null);
  const W = 640, H = height, pad = { l: 28, r: 10, t: 12, b: 24 };
  const max = Math.max(4, ...data.map((d) => d.count));
  const x = (i: number) => pad.l + (i * (W - pad.l - pad.r)) / Math.max(1, data.length - 1);
  const y = (v: number) => H - pad.b - (v / max) * (H - pad.t - pad.b);
  const pts = data.map((d, i) => [x(i), y(d.count)] as const);
  const line = pts.map((p, i) => (i === 0 ? `M${p[0]},${p[1]}` : `C${(pts[i - 1][0] + p[0]) / 2},${pts[i - 1][1]} ${(pts[i - 1][0] + p[0]) / 2},${p[1]} ${p[0]},${p[1]}`)).join(" ");
  const area = `${line} L${x(data.length - 1)},${H - pad.b} L${x(0)},${H - pad.b} Z`;
  const ticks = [0, Math.round(max / 2), max];
  return (
    <div style={{ position: "relative" }}>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Leads per day, last 14 days" onMouseLeave={() => setHover(null)}>
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="var(--brand)" stopOpacity=".28" /><stop offset="1" stopColor="var(--brand)" stopOpacity="0" /></linearGradient>
        </defs>
        {ticks.map((t) => (
          <g key={t}><line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} stroke="var(--border)" strokeDasharray="3 4" /><text x={pad.l - 8} y={y(t) + 4} textAnchor="end" fontSize="10.5" fill="var(--muted)">{t}</text></g>
        ))}
        <path d={area} fill={`url(#${id})`} />
        <path d={line} fill="none" stroke="var(--brand)" strokeWidth="2.5" strokeLinecap="round" />
        {data.map((d, i) => (i % 2 === 0 || i === data.length - 1) && (
          <text key={d.date} x={x(i)} y={H - 6} textAnchor="middle" fontSize="10.5" fill="var(--muted)">{new Date(d.date).toLocaleDateString(undefined, { day: "numeric", month: "short" })}</text>
        ))}
        {data.map((d, i) => (
          <rect key={i} x={x(i) - 22} y={0} width={44} height={H} fill="transparent" onMouseEnter={() => setHover(i)} />
        ))}
        {hover !== null && <g><line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} stroke="var(--brand)" strokeOpacity=".35" /><circle cx={x(hover)} cy={y(data[hover].count)} r="5" fill="var(--surface)" stroke="var(--brand)" strokeWidth="2.5" /></g>}
      </svg>
      {hover !== null && (
        <div style={{ position: "absolute", left: `${(x(hover) / W) * 100}%`, top: 0, transform: "translate(-50%, -4px)", background: "var(--text)", color: "var(--bg)", padding: "4px 10px", borderRadius: 8, fontSize: 12, pointerEvents: "none", whiteSpace: "nowrap" }}>
          <b>{data[hover].count}</b> lead{data[hover].count === 1 ? "" : "s"} · {new Date(data[hover].date).toLocaleDateString(undefined, { day: "numeric", month: "short" })}
        </div>
      )}
    </div>
  );
}

/** Donut with centre label + legend. */
export function Donut({ items, centre }: { items: { name: string; value: number; color: string }[]; centre: string }) {
  const total = items.reduce((a, b) => a + b.value, 0) || 1;
  const R = 52, C = 2 * Math.PI * R;
  let off = 0;
  return (
    <div className="row" style={{ gap: 22, alignItems: "center" }}>
      <svg viewBox="0 0 140 140" width="140" height="140" role="img" aria-label="Leads by source" style={{ flex: "none" }}>
        <circle cx="70" cy="70" r={R} fill="none" stroke="var(--surface-2)" strokeWidth="18" />
        {items.map((it) => {
          const len = (it.value / total) * C;
          const el = <circle key={it.name} cx="70" cy="70" r={R} fill="none" stroke={it.color} strokeWidth="18" strokeDasharray={`${Math.max(0, len - 2)} ${C - len + 2}`} strokeDashoffset={-off} transform="rotate(-90 70 70)" />;
          off += len;
          return el;
        })}
        <text x="70" y="68" textAnchor="middle" fontSize="24" fontWeight="700" fill="var(--text)">{centre}</text>
        <text x="70" y="86" textAnchor="middle" fontSize="11" fill="var(--muted)">total leads</text>
      </svg>
      <div className="legend">
        {items.map((it) => (
          <div className="li" key={it.name}><i style={{ background: it.color }} /><span className="t2">{it.name}</span><span>{it.value} <span className="muted small">({Math.round((it.value / total) * 100)}%)</span></span></div>
        ))}
      </div>
    </div>
  );
}

export function Funnel({ rows }: { rows: { label: string; value: number; color: string }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <div className="funnel">
      {rows.map((r) => (
        <div className="fr" key={r.label}>
          <span className="t2">{r.label}</span>
          <div className="bar"><i style={{ width: `${(r.value / max) * 100}%`, background: r.color }} /></div>
          <b className="mono" style={{ textAlign: "right" }}>{r.value}</b>
        </div>
      ))}
    </div>
  );
}
