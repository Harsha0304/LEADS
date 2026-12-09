import { FormEvent, useState } from "react";
import { UserPlus } from "lucide-react";
import { api, User } from "../api";
import { Avatar, Empty, Modal, SkelRows, useFetch, useToast } from "../ui";

type Perf = { id: number; name: string; open: number; won: number; overdue: number; calls7: number };

export default function Team({ isAdmin }: { isAdmin: boolean }) {
  const toast = useToast();
  const users = useFetch(() => (isAdmin ? api<User[]>("/auth/users/") : Promise.resolve([] as User[])), [isAdmin]);
  const perf = useFetch(() => api<{ agents?: Perf[] }>("/dashboard/"), []);
  const [adding, setAdding] = useState(false);
  const [f, setF] = useState({ name: "", email: "", phone: "", role: "agent", password: "" });
  const [err, setErr] = useState("");

  async function add(e: FormEvent) {
    e.preventDefault(); setErr("");
    try { await api("/auth/users/", { method: "POST", body: f }); toast("User created"); setAdding(false); setF({ name: "", email: "", phone: "", role: "agent", password: "" }); users.reload(); }
    catch (x: any) { setErr(x.message); }
  }
  const toggle = (u: User) => api(`/auth/users/${u.id}/`, { method: "PATCH", body: { is_active: !u.is_active } }).then(() => { toast(u.is_active ? "User deactivated" : "User activated"); users.reload(); }).catch((x) => toast(x.message, "err"));
  const stats = new Map((perf.data?.agents ?? []).map((a) => [a.id, a]));

  return (
    <>
      <div className="page-head"><div><h1>Team</h1><p>{isAdmin ? "Manage who can access the platform." : "Your sales team's workload."}</p></div>{isAdmin && <button className="btn" onClick={() => setAdding(true)}><UserPlus size={16} /> Add user</button>}</div>
      <div className="card">
        {isAdmin ? (
          users.loading ? <SkelRows /> : (
            <div className="table-wrap"><table className="tbl">
              <thead><tr><th>Person</th><th>Role</th><th className="hide-sm">Open leads</th><th className="hide-sm">Won</th><th>Status</th><th /></tr></thead>
              <tbody>{(users.data ?? []).map((u) => { const s = stats.get(u.id); return (
                <tr key={u.id} style={{ cursor: "default" }}>
                  <td><div className="person"><Avatar name={u.name} /><div><b>{u.name}</b><span>{u.email}{u.phone ? ` · ${u.phone}` : ""}</span></div></div></td>
                  <td><span className="tag" style={{ textTransform: "capitalize" }}>{u.role}</span></td>
                  <td className="hide-sm mono">{s?.open ?? "—"}</td><td className="hide-sm mono">{s?.won ?? "—"}</td>
                  <td><span className={`badge-st ${u.is_active ? "st-won" : "st-unreachable"}`}>{u.is_active ? "Active" : "Inactive"}</span></td>
                  <td style={{ textAlign: "right" }}><button className="btn ghost sm" onClick={() => toggle(u)}>{u.is_active ? "Deactivate" : "Activate"}</button></td>
                </tr>); })}</tbody>
            </table></div>
          )
        ) : perf.loading ? <SkelRows /> : !(perf.data?.agents?.length) ? <Empty title="No agents yet" /> : (
          <div className="table-wrap"><table className="tbl"><thead><tr><th>Agent</th><th>Open leads</th><th>Won</th><th>Calls (7d)</th><th>Overdue</th></tr></thead>
            <tbody>{perf.data.agents.map((a) => <tr key={a.id} style={{ cursor: "default" }}><td><div className="person"><Avatar name={a.name} /><b>{a.name}</b></div></td><td className="mono">{a.open}</td><td className="mono">{a.won}</td><td className="mono">{a.calls7}</td><td className="mono" style={{ color: a.overdue ? "var(--bad)" : undefined }}>{a.overdue}</td></tr>)}</tbody></table></div>
        )}
      </div>
      {adding && (
        <Modal title="Add a team member" onClose={() => setAdding(false)} footer={<><button className="btn secondary" onClick={() => setAdding(false)}>Cancel</button><button className="btn" form="newuser">Create user</button></>}>
          <form id="newuser" onSubmit={add} style={{ display: "grid", gap: 14 }}>
            <div className="form-2"><label className="field">Full name<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required autoFocus /></label><label className="field">Role<select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="agent">Agent</option><option value="manager">Manager</option><option value="admin">Admin</option></select></label></div>
            <label className="field">Email<input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></label>
            <label className="field">Phone (rings for office-line calls)<input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} placeholder="98765 43210" /></label>
            <label className="field">Temporary password<input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required minLength={12} placeholder="At least 12 characters" /></label>
            {err && <p className="err-text">{err}</p>}
          </form>
        </Modal>
      )}
    </>
  );
}
