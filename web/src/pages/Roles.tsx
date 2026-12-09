import { Fragment } from "react";
import { Check, Lock, Monitor, ShieldCheck, Smartphone } from "lucide-react";
import { api } from "../api";
import { SkelRows, useFetch, useToast } from "../ui";

type P = { key: string; group: string; label: string; where: "web" | "app" | "both"; admin_only: boolean };
type Data = { permissions: P[]; roles: Record<string, string[]> };
const Where = ({ w }: { w: P["where"] }) => (
  <span className="tag" title={w === "web" ? "Desktop website only" : w === "app" ? "Android app only" : "Both desktop and Android"}>
    {w !== "app" && <Monitor size={12} />}{w !== "web" && <Smartphone size={12} />} {w === "both" ? "Both" : w === "web" ? "Desktop" : "Android"}
  </span>
);

export default function Roles() {
  const toast = useToast();
  const d = useFetch(() => api<Data>("/auth/roles/"), []);
  if (!d.data) return <SkelRows n={8} />;
  const { permissions, roles } = d.data;
  const groups = [...new Set(permissions.map((p) => p.group))];

  async function toggle(role: string, p: P, allowed: boolean) {
    try {
      const r = await api<{ roles: Data["roles"] }>("/auth/roles/", { method: "POST", body: { role, perm: p.key, allowed } });
      d.setData({ ...d.data!, roles: r.roles });
      toast(`${allowed ? "Allowed" : "Removed"}: ${p.label} for ${role}s`);
    } catch (e: any) { toast(e.message, "err"); }
  }

  return (
    <>
      <div className="page-head"><div><h1>Roles &amp; access</h1><p>Decide exactly what each role can do, and where (desktop website or Android app). Changes apply within seconds.</p></div></div>
      <div className="card card-pad" style={{ marginBottom: 16 }}>
        <div className="row wrap" style={{ gap: 18 }}>
          <span className="row"><ShieldCheck size={16} /> <b>Admin</b> always has full access, so you can never lock yourself out.</span>
          <span className="muted small"><Lock size={12} style={{ verticalAlign: -1 }} /> Integrations and Roles can only ever belong to the admin.</span>
        </div>
      </div>
      <div className="card">
        <div className="table-wrap"><table className="tbl roles-tbl">
          <thead><tr><th>Permission</th><th>Where</th><th style={{ textAlign: "center" }}>Admin</th><th style={{ textAlign: "center" }}>Manager</th><th style={{ textAlign: "center" }}>Agent</th></tr></thead>
          <tbody>
            {groups.map((g) => (
              <Fragment key={g}>
                <tr className="grp" style={{ cursor: "default" }}><td colSpan={5}>{g}</td></tr>
                {permissions.filter((p) => p.group === g).map((p) => (
                  <tr key={p.key} style={{ cursor: "default" }}>
                    <td>{p.label}</td><td><Where w={p.where} /></td>
                    <td style={{ textAlign: "center" }}><Check size={17} style={{ color: "var(--ok)" }} /></td>
                    {(["manager", "agent"] as const).map((r) => {
                      const on = roles[r].includes(p.key);
                      return <td key={r} style={{ textAlign: "center" }}>
                        {p.admin_only ? <Lock size={14} className="muted" /> :
                          <button type="button" role="switch" aria-checked={on} aria-label={`${p.label} for ${r}`} className={`switch ${on ? "on" : ""}`} onClick={() => toggle(r, p, !on)}><span /></button>}
                      </td>;
                    })}
                  </tr>
                ))}
              </Fragment>
            ))}
          </tbody>
        </table></div>
      </div>
    </>
  );
}
