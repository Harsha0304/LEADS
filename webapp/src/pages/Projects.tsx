/* Projects and their brochures / price lists / plans. Managers upload; everyone can open and share. */
import { FormEvent, useState } from "react";
import { Building2, Eye, EyeOff, FileText, MapPin, Pencil, Plus, Upload } from "lucide-react";
import { api, can, User } from "../api";
import { DOC_KINDS, Doc, Project } from "../Sales";
import { Empty, Modal, SkelRows, useFetch, useToast } from "../ui";

const STATUS: Record<string, string> = { upcoming: "Upcoming", selling: "Now selling", sold_out: "Sold out" };
const ACCEPT = "application/pdf,image/jpeg,image/png,image/webp";

function ProjectForm({ p, onClose, onDone }: { p?: Project; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [f, setF] = useState({ name: p?.name ?? "", location: p?.location ?? "", map_url: p?.map_url ?? "", price_range: p?.price_range ?? "", status: p?.status ?? "selling", description: p?.description ?? "", is_active: p?.is_active ?? true });
  const [busy, setBusy] = useState(false);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  async function save(e: FormEvent) {
    e.preventDefault(); setBusy(true);
    try { await api(p ? `/projects/${p.id}/` : "/projects/", { method: p ? "PATCH" : "POST", body: f }); toast("Project saved"); onDone(); onClose(); }
    catch (x: any) { toast(x.message, "err"); } finally { setBusy(false); }
  }
  return (
    <Modal title={p ? `Edit ${p.name}` : "Add a project"} onClose={onClose} footer={<><button className="btn secondary" onClick={onClose}>Cancel</button><button className="btn" form="proj" disabled={busy}>Save</button></>}>
      <form id="proj" onSubmit={save} style={{ display: "grid", gap: 12 }}>
        <div className="form-2"><label className="field">Name *<input value={f.name} onChange={set("name")} required autoFocus /></label><label className="field">Location<input value={f.location} onChange={set("location")} placeholder="e.g. Oragadam, Chennai" /></label></div>
        <div className="form-2"><label className="field">Price range<input value={f.price_range} onChange={set("price_range")} placeholder="₹18 – 35 L" /></label>
          <label className="field">Status<select value={f.status} onChange={set("status")}>{Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label></div>
        <label className="field">Google Maps link<input type="url" value={f.map_url} onChange={set("map_url")} placeholder="https://maps.app.goo.gl/…" /></label>
        <label className="field">Key details for agents<textarea rows={4} value={f.description} onChange={set("description")} placeholder="Plot sizes, approvals (DTCP / RERA no.), amenities, distance from landmarks…" /></label>
        {p && <label className="row small" style={{ gap: 8 }}><input type="checkbox" checked={f.is_active} onChange={set("is_active")} /> Active (switch off to hide it and stop its shared links)</label>}
      </form>
    </Modal>
  );
}

function UploadForm({ p, onClose, onDone }: { p: Project; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState("brochure");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function go(e: FormEvent) {
    e.preventDefault(); if (!file) return;
    setBusy(true); setErr("");
    try {
      const r = await api<{ document: Doc; upload: { url: string; fields: Record<string, string> } }>(`/projects/${p.id}/documents/`,
        { method: "POST", body: { title, kind, filename: file.name, content_type: file.type, size: file.size } });
      const fd = new FormData();
      Object.entries(r.upload.fields).forEach(([k, v]) => fd.append(k, v));
      fd.append("file", file);
      let res: Response;
      try { res = await fetch(r.upload.url, { method: "POST", body: fd }); }
      catch { throw new Error("The browser could not reach storage. The S3 bucket needs to allow uploads from this website (CORS). Ask your admin."); }
      if (!res.ok) throw new Error(`Storage refused the file (HTTP ${res.status}).`);
      await api(`/documents/${r.document.id}/complete/`, { method: "POST" });
      toast("Uploaded"); onDone(); onClose();
    } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  }
  return (
    <Modal title={`Upload to ${p.name}`} onClose={onClose} footer={<><button className="btn secondary" onClick={onClose}>Cancel</button><button className="btn" form="up" disabled={busy || !file}>{busy ? "Uploading…" : "Upload"}</button></>}>
      <form id="up" onSubmit={go} style={{ display: "grid", gap: 12 }}>
        <input type="file" accept={ACCEPT} onChange={(e) => { const f = e.target.files?.[0] ?? null; setFile(f); if (f && !title) setTitle(f.name.replace(/\.[^.]+$/, "")); }} aria-label="File" />
        <div className="form-2"><label className="field">Title<input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Phase 2 brochure" /></label>
          <label className="field">Type<select value={kind} onChange={(e) => setKind(e.target.value)}>{Object.entries(DOC_KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label></div>
        <span className="muted small">PDF or image, up to 25 MB. Stored privately; customers only get tracked links.</span>
        {err && <p className="err-text">{err}</p>}
      </form>
    </Modal>
  );
}

export default function Projects({ user }: { user: User }) {
  const toast = useToast();
  const manage = can(user, "projects.manage");
  const list = useFetch(() => api<Project[]>("/projects/"), []);
  const [edit, setEdit] = useState<Project | "new" | null>(null);
  const [up, setUp] = useState<Project | null>(null);
  const open = (d: Doc) => {
    const w = window.open("", "_blank");
    api<{ url: string }>(`/documents/${d.id}/url/`).then((r) => { if (w) w.location.href = r.url; }).catch((e) => { w?.close(); toast(e.message, "err"); });
  };
  const toggle = (d: Doc) => api(`/documents/${d.id}/`, { method: "PATCH", body: { is_active: !d.is_active } }).then(() => { toast(d.is_active ? "Hidden; its links stop working" : "Visible again"); list.reload(); });

  return (
    <>
      <div className="page-head">
        <div><h1>Projects</h1><p>Brochures, price lists and plans to send customers. You get an alert when a customer opens one.</p></div>
        {manage && <button className="btn" onClick={() => setEdit("new")}><Plus size={16} /> Add project</button>}
      </div>
      {list.loading && !list.data ? <SkelRows /> : (list.data ?? []).length === 0 ? (
        <div className="card"><Empty icon={<Building2 size={24} />} title="No projects yet" hint={manage ? "Add your first project, then upload its brochure." : "A manager adds projects and brochures here."} /></div>
      ) : (
        <div className="proj-grid">
          {list.data!.map((p) => (
            <div key={p.id} className="card card-pad" style={{ opacity: p.is_active ? 1 : 0.6 }}>
              <div className="row between" style={{ alignItems: "flex-start" }}>
                <div><h3 style={{ margin: 0 }}>{p.name}</h3>{p.location && <div className="muted small"><MapPin size={12} style={{ verticalAlign: -2 }} /> {p.map_url ? <a href={p.map_url} target="_blank" rel="noreferrer">{p.location}</a> : p.location}</div>}</div>
                <span className="tag">{p.is_active ? STATUS[p.status] : "Switched off"}</span>
              </div>
              {p.price_range && <div style={{ marginTop: 8 }}><b>{p.price_range}</b></div>}
              {p.description && <p className="t2 small" style={{ whiteSpace: "pre-wrap", margin: "8px 0 0" }}>{p.description}</p>}
              <div style={{ display: "grid", gap: 6, marginTop: 12 }}>
                {p.documents.length === 0 && <span className="muted small">No files yet.</span>}
                {p.documents.map((d) => (
                  <div key={d.id} className="row between doc-row" style={{ opacity: d.is_active ? 1 : 0.55 }}>
                    <button className="linkbtn row" style={{ color: "inherit", textDecoration: "none", gap: 8 }} onClick={() => open(d)}><FileText size={16} /><span style={{ textAlign: "left" }}><b>{d.title}</b><div className="muted small">{DOC_KINDS[d.kind]} · {(d.size_bytes / 1048576).toFixed(1)} MB{d.shares ? ` · sent ${d.shares}×` : ""}</div></span></button>
                    {manage && <button className="btn ghost sm" title={d.is_active ? "Hide" : "Show"} aria-label={d.is_active ? "Hide document" : "Show document"} onClick={() => toggle(d)}>{d.is_active ? <EyeOff size={14} /> : <Eye size={14} />}</button>}
                  </div>
                ))}
              </div>
              <div className="row wrap" style={{ marginTop: 12 }}>
                <span className="muted small grow">{p.leads} lead{p.leads === 1 ? "" : "s"}</span>
                {manage && <><button className="btn secondary sm" onClick={() => setUp(p)}><Upload size={14} /> Upload</button><button className="btn ghost sm" onClick={() => setEdit(p)}><Pencil size={14} /> Edit</button></>}
              </div>
            </div>
          ))}
        </div>
      )}
      {edit && <ProjectForm p={edit === "new" ? undefined : edit} onClose={() => setEdit(null)} onDone={list.reload} />}
      {up && <UploadForm p={up} onClose={() => setUp(null)} onDone={list.reload} />}
    </>
  );
}
