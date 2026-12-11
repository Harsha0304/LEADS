import { FormEvent, useEffect, useState } from "react";
import { Check, Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import { Empty, SkelRows, fmtDateTime, timeAgo, useFetch, useToast } from "../ui";

type Cfg = { assignment_mode: string; claim_timeout_minutes: number; welcome_enabled: boolean; welcome_template: number | null; nudge_enabled: boolean; nudge_after_days: number; nudge_template: number | null; sla_minutes: number; followup_reminders: boolean; mask_phone_for_agents: boolean; require_next_followup: boolean; last_cycle_at: string | null };
type Quick = { id: number; title: string; body: string; is_active: boolean };
type Inc = { per_won: string; per_site_visit: string; percent_of_deal: string; bonus_wins_threshold: number; bonus_amount: string };
type Tpl = { id: number; name: string; label: string; body: string; variables: string[]; purpose: string; language: string; is_active: boolean };
type Rule = { id: number; keyword: string; template: number; template_label: string; is_active: boolean };

function Switch({ on, set, disabled }: { on: boolean; set: (v: boolean) => void; disabled?: boolean }) {
  return <button type="button" role="switch" aria-checked={on} disabled={disabled} className={`switch ${on ? "on" : ""}`} onClick={() => set(!on)}><span /></button>;
}
const Row = ({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) => (
  <div className="set-row"><div><b>{title}</b>{hint && <div className="muted small">{hint}</div>}</div><div>{children}</div></div>
);

export default function SettingsPage({ isAdmin }: { isAdmin: boolean }) {
  const toast = useToast();
  const cfg = useFetch(() => api<Cfg>("/automation/settings/"), []);
  const inc = useFetch(() => api<Inc>("/automation/incentive/"), []);
  const tpls = useFetch(() => api<Tpl[]>("/whatsapp/templates/"), []);
  const rules = useFetch(() => api<Rule[]>("/automation/rules/"), []);
  const quick = useFetch(() => api<Quick[]>("/whatsapp/quick-messages/"), []);
  const [nq, setNq] = useState({ title: "", body: "" });
  const [c, setC] = useState<Cfg | null>(null);
  const [i, setI] = useState<Inc | null>(null);
  const [nr, setNr] = useState({ keyword: "", template: "" });
  const [nt, setNt] = useState({ name: "", label: "", body: "", variables: "", purpose: "welcome", language: "en" });
  useEffect(() => { if (cfg.data) setC(cfg.data); }, [cfg.data]);
  useEffect(() => { if (inc.data) setI(inc.data); }, [inc.data]);
  if (!c || !i) return <SkelRows n={8} />;

  const ro = !isAdmin;
  const save = (path: string, body: unknown, ok = "Saved") => api(path, { method: "PATCH", body }).then(() => toast(ok)).catch((e) => toast(e.message, "err"));
  const upd = (patch: Partial<Cfg>) => { setC({ ...c, ...patch }); save("/automation/settings/", patch); };
  const wtpl = (tpls.data ?? []).filter((t) => t.is_active);

  async function addQuick(e: FormEvent) { e.preventDefault(); try { await api("/whatsapp/quick-messages/", { method: "POST", body: nq }); setNq({ title: "", body: "" }); quick.reload(); toast("Message added"); } catch (x: any) { toast(x.message, "err"); } }
  async function addRule(e: FormEvent) { e.preventDefault(); try { await api("/automation/rules/", { method: "POST", body: { keyword: nr.keyword, template: Number(nr.template) } }); setNr({ keyword: "", template: "" }); rules.reload(); toast("Rule added"); } catch (x: any) { toast(x.message, "err"); } }
  async function addTpl(e: FormEvent) {
    e.preventDefault();
    try { await api("/whatsapp/templates/", { method: "POST", body: { ...nt, language: nt.language.trim() || "en", variables: nt.variables.split(",").map((s) => s.trim()).filter(Boolean) } }); setNt({ name: "", label: "", body: "", variables: "", purpose: "welcome", language: "en" }); tpls.reload(); toast("Template added"); }
    catch (x: any) { toast(x.message, "err"); }
  }

  return (
    <>
      <div className="page-head"><div><h1>Automation &amp; setup</h1><p>{ro ? "View-only. Ask an admin to change these." : "Changes save instantly. WhatsApp, S3 and ad accounts are under Integrations."}</p></div></div>
      <div className="settings-grid">
        <div className="stack">
          <div className="card card-pad">
            <h3>Lead distribution</h3>
            <Row title="How new leads are assigned" hint="Claim pool alerts everyone and the fastest agent wins. Auto-assign picks the least busy agent.">
              <select disabled={ro} value={c.assignment_mode} onChange={(e) => upd({ assignment_mode: e.target.value })}><option value="claim">Claim pool (first come)</option><option value="auto">Auto-assign (least busy)</option></select>
            </Row>
            {c.assignment_mode === "claim" && <Row title="Auto-assign if nobody claims within" hint="Safety net so no lead is left waiting."><span className="row"><input disabled={ro} type="number" min={1} max={240} style={{ width: 80 }} value={c.claim_timeout_minutes} onChange={(e) => setC({ ...c, claim_timeout_minutes: Number(e.target.value) })} onBlur={() => upd({ claim_timeout_minutes: c.claim_timeout_minutes })} /> min</span></Row>}
            <Row title="First-contact deadline (SLA)" hint="Agent and managers are alerted if the customer isn't contacted in time."><span className="row"><input disabled={ro} type="number" min={1} max={1440} style={{ width: 80 }} value={c.sla_minutes} onChange={(e) => setC({ ...c, sla_minutes: Number(e.target.value) })} onBlur={() => upd({ sla_minutes: c.sla_minutes })} /> min</span></Row>
            <Row title="Follow-up reminders" hint="Alert the agent 15 minutes before and again when a follow-up is due."><Switch disabled={ro} on={c.followup_reminders} set={(v) => upd({ followup_reminders: v })} /></Row>
            <Row title="Always book the next follow-up" hint="An agent closing a follow-up on an open lead must schedule the next one, so no lead goes cold."><Switch disabled={ro} on={c.require_next_followup} set={(v) => upd({ require_next_followup: v })} /></Row>
            <p className="muted small" style={{ margin: "8px 0 0" }}>Reminders and timeouts last ran: {c.last_cycle_at ? <b title={fmtDateTime(c.last_cycle_at)}>{timeAgo(c.last_cycle_at)}</b> : <b style={{ color: "var(--warn)" }}>never</b>}. They run every minute while anyone has the app open.</p>
          </div>

          <div className="card card-pad">
            <h3>WhatsApp automation</h3>
            <Row title="Instant welcome message" hint="Sent from the company number the second a lead arrives."><Switch disabled={ro} on={c.welcome_enabled} set={(v) => upd({ welcome_enabled: v })} /></Row>
            <Row title="Default welcome template"><select disabled={ro} value={c.welcome_template ?? ""} onChange={(e) => upd({ welcome_template: e.target.value ? Number(e.target.value) : null })}><option value="">None</option>{wtpl.map((t) => <option key={t.id} value={t.id}>{t.label || t.name}</option>)}</select></Row>
            <Row title="Nudge cold leads" hint="One gentle follow-up if the customer has gone quiet."><Switch disabled={ro} on={c.nudge_enabled} set={(v) => upd({ nudge_enabled: v })} /></Row>
            {c.nudge_enabled && <>
              <Row title="Nudge after"><span className="row"><input disabled={ro} type="number" min={1} max={60} style={{ width: 80 }} value={c.nudge_after_days} onChange={(e) => setC({ ...c, nudge_after_days: Number(e.target.value) })} onBlur={() => upd({ nudge_after_days: c.nudge_after_days })} /> days</span></Row>
              <Row title="Nudge template"><select disabled={ro} value={c.nudge_template ?? ""} onChange={(e) => upd({ nudge_template: e.target.value ? Number(e.target.value) : null })}><option value="">None</option>{wtpl.map((t) => <option key={t.id} value={t.id}>{t.label || t.name}</option>)}</select></Row>
            </>}
            <h4 style={{ margin: "18px 0 8px" }}>Campaign-specific messages</h4>
            <p className="muted small" style={{ margin: "0 0 8px" }}>If the campaign or ad name contains a keyword, that template is sent instead of the default.</p>
            {(rules.data ?? []).length === 0 ? <p className="muted small">No rules yet.</p> : (rules.data ?? []).map((r) => (
              <div className="row between" key={r.id} style={{ padding: "6px 0" }}><span><span className="tag">“{r.keyword}”</span> → {r.template_label}</span>{isAdmin && <button className="btn ghost sm" aria-label="Delete rule" onClick={() => api(`/automation/rules/${r.id}/`, { method: "DELETE" }).then(rules.reload)}><Trash2 size={14} /></button>}</div>
            ))}
            {isAdmin && <form className="row wrap" onSubmit={addRule} style={{ marginTop: 10 }}>
              <input placeholder="Keyword e.g. villa" value={nr.keyword} onChange={(e) => setNr({ ...nr, keyword: e.target.value })} required />
              <select value={nr.template} onChange={(e) => setNr({ ...nr, template: e.target.value })} required><option value="">Template…</option>{wtpl.map((t) => <option key={t.id} value={t.id}>{t.label || t.name}</option>)}</select>
              <button className="btn secondary sm"><Plus size={14} /> Add rule</button>
            </form>}
          </div>

          <div className="card card-pad">
            <h3>Security &amp; fraud control</h3>
            <Row title="Hide customer phone numbers from agents" hint="Agents call and WhatsApp through the company lines only, so numbers can't be copied to personal phones."><Switch disabled={ro} on={c.mask_phone_for_agents} set={(v) => upd({ mask_phone_for_agents: v })} /></Row>
          </div>

          <div className="card card-pad">
            <h3>Incentive plan</h3>
            <p className="muted small" style={{ margin: "0 0 10px" }}>Drives the incentive amounts on the leaderboard and reports.</p>
            <div className="form-2">
              {([["per_won", "Per deal won (₹)"], ["per_site_visit", "Per site visit (₹)"], ["percent_of_deal", "% of deal value"], ["bonus_wins_threshold", "Bonus when wins reach"], ["bonus_amount", "Bonus amount (₹)"]] as const).map(([k, l]) => (
                <label className="field" key={k}>{l}<input disabled={ro} inputMode="decimal" value={String(i[k])} onChange={(e) => setI({ ...i, [k]: e.target.value } as Inc)} /></label>
              ))}
            </div>
            {isAdmin && <button className="btn" style={{ marginTop: 14 }} onClick={() => save("/automation/incentive/", i, "Incentive plan saved")}><Check size={15} /> Save plan</button>}
          </div>
        </div>

        <div className="stack">
          <div className="card card-pad">
            <h3>Quick messages (own WhatsApp)</h3>
            <p className="muted small" style={{ margin: "0 0 10px" }}>Ready-made texts agents send from their own WhatsApp. Use {"{first_name}"}, {"{name}"}, {"{project}"}, {"{agent}"}, {"{link}"} (brochure link). No Meta approval needed.</p>
            {(quick.data ?? []).map((q) => (
              <div key={q.id} style={{ padding: "10px 0", borderTop: "1px solid var(--border)", opacity: q.is_active ? 1 : 0.55 }}>
                <div className="row between"><b>{q.title}</b>{isAdmin && <span className="row" style={{ gap: 4 }}>
                  <button className="btn ghost sm" onClick={() => api(`/whatsapp/quick-messages/${q.id}/`, { method: "PATCH", body: { is_active: !q.is_active } }).then(quick.reload)}>{q.is_active ? "Hide" : "Show"}</button>
                  <button className="btn ghost sm" aria-label="Delete message" onClick={() => confirm(`Delete "${q.title}"?`) && api(`/whatsapp/quick-messages/${q.id}/`, { method: "DELETE" }).then(quick.reload)}><Trash2 size={14} /></button></span>}</div>
                <div className="t2 small" style={{ whiteSpace: "pre-wrap", marginTop: 4 }}>{q.body}</div>
              </div>
            ))}
            {isAdmin && <form onSubmit={addQuick} style={{ display: "grid", gap: 8, marginTop: 12 }}>
              <input placeholder="Title, e.g. Price list" value={nq.title} onChange={(e) => setNq({ ...nq, title: e.target.value })} required maxLength={80} />
              <textarea rows={3} placeholder="Hello {first_name}, ..." value={nq.body} onChange={(e) => setNq({ ...nq, body: e.target.value })} required maxLength={1500} />
              <button className="btn secondary sm" style={{ justifySelf: "start" }}><Plus size={14} /> Add message</button>
            </form>}
          </div>
          <div className="card card-pad">
            <h3>WhatsApp templates</h3>
            <p className="muted small" style={{ margin: "0 0 10px" }}>Must match templates approved in Meta Business Manager. Use {"{{1}}"}, {"{{2}}"} for variables.</p>
            {!tpls.data ? <SkelRows n={3} /> : tpls.data.length === 0 ? <Empty title="No templates" /> : tpls.data.map((t) => (
              <div key={t.id} style={{ padding: "10px 0", borderTop: "1px solid var(--border)" }}>
                <div className="row between"><b>{t.label || t.name}</b><span className="tag">{t.purpose}</span></div>
                <div className="muted small mono">{t.name} · {t.language}</div>
                <div className="t2 small" style={{ marginTop: 4 }}>{t.body}</div>
              </div>
            ))}
            {isAdmin && <form onSubmit={addTpl} style={{ display: "grid", gap: 8, marginTop: 12 }}>
              <div className="form-2"><input placeholder="Meta template name" value={nt.name} onChange={(e) => setNt({ ...nt, name: e.target.value })} required /><input placeholder="Friendly label" value={nt.label} onChange={(e) => setNt({ ...nt, label: e.target.value })} /></div>
              <textarea rows={2} placeholder="Message body with {{1}} {{2}}" value={nt.body} onChange={(e) => setNt({ ...nt, body: e.target.value })} required />
              <div className="form-2"><input placeholder="Variables: first_name, campaign" value={nt.variables} onChange={(e) => setNt({ ...nt, variables: e.target.value })} />
                <input placeholder="Language code: en, en_US, hi, ta" value={nt.language} onChange={(e) => setNt({ ...nt, language: e.target.value })} required /></div>
              <div className="form-2"><select value={nt.purpose} onChange={(e) => setNt({ ...nt, purpose: e.target.value })}><option value="welcome">Welcome</option><option value="nudge">Nudge</option><option value="general">General</option></select></div>
              <button className="btn secondary sm" style={{ justifySelf: "start" }}><Plus size={14} /> Add template</button>
            </form>}
          </div>
        </div>
      </div>
    </>
  );
}
