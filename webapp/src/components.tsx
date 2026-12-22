import { FormEvent, useState } from "react";
import { Trash2, Trophy } from "lucide-react";
import { api } from "./api";
import { Modal, useToast } from "./ui";

export const inr = (n: number) => "₹" + Math.round(n).toLocaleString("en-IN");
export const inrShort = (n: number) => (n >= 1e7 ? `₹${(n / 1e7).toFixed(2)} Cr` : n >= 1e5 ? `₹${(n / 1e5).toFixed(1)} L` : inr(n));

/** Asked whenever a lead is moved to Won: the deal value feeds revenue + incentive reports. */
export function DealModal({ onConfirm, onClose }: { onConfirm: (value: string) => void; onClose: () => void }) {
  const [v, setV] = useState("");
  const submit = (e: FormEvent) => { e.preventDefault(); onConfirm(v.replace(/[^0-9.]/g, "")); };
  return (
    <Modal title="Congratulations on the win!" onClose={onClose}
      footer={<><button className="btn secondary" onClick={() => onConfirm("")}>Skip</button><button className="btn" form="deal">Save deal</button></>}>
      <form id="deal" onSubmit={submit} style={{ display: "grid", gap: 12 }}>
        <div className="row" style={{ gap: 10 }}><Trophy size={22} style={{ color: "var(--warn)" }} /><span className="t2">Enter the deal value so it counts towards revenue and incentives.</span></div>
        <label className="field">Deal value (₹)<input inputMode="decimal" autoFocus value={v} onChange={(e) => setV(e.target.value)} placeholder="e.g. 6500000" /></label>
        {v && <span className="muted small">= {inrShort(Number(v.replace(/[^0-9.]/g, "")) || 0)}</span>}
      </form>
    </Modal>
  );
}

/** Admin-only: permanently delete one call recording (the server refuses everyone else too). */
export function DeleteRecordingButton({ id, onDone }: { id: string; onDone: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  async function go() {
    if (!confirm("Delete this call recording permanently?\n\nIt will be removed from the call library and the lead. This cannot be undone.")) return;
    setBusy(true);
    try {
      const r = await api<{ file_deleted: boolean }>(`/recordings/${id}/`, { method: "DELETE" });
      toast(r.file_deleted ? "Recording deleted" : "Recording deleted from the app. The audio file stays in storage (the storage keys cannot delete files).");
      onDone();
    } catch (x: any) { toast(x.message, "err"); setBusy(false); }
  }
  return <button className="btn ghost sm" style={{ color: "var(--bad)" }} disabled={busy} aria-label="Delete recording" title="Delete recording" onClick={go}><Trash2 size={14} /></button>;
}
