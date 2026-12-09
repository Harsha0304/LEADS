import { FormEvent, useEffect, useRef, useState } from "react";
import { AlertCircle, Bot, Check, CheckCheck, Clock, Send } from "lucide-react";
import { api } from "./api";
import { Empty, SkelRows, fmtDateTime, useFetch, useToast } from "./ui";
import { MessageCircle } from "lucide-react";

type Msg = { id: number; direction: "in" | "out"; kind: string; body: string; template_name: string; state: string; error: string; sent_by_name: string | null; automated: boolean; created_at: string };
type Tpl = { id: number; label: string; name: string; body: string };

const Tick = ({ s }: { s: string }) =>
  s === "read" ? <CheckCheck size={13} style={{ color: "#34b7f1" }} /> : s === "delivered" ? <CheckCheck size={13} /> : s === "sent" ? <Check size={13} />
    : s === "failed" ? <AlertCircle size={13} style={{ color: "var(--danger)" }} /> : <Clock size={12} />;

/** Shared company WhatsApp thread. Every outgoing message is stamped with the staff member who sent it. */
export default function Chat({ leadId, onSent, height = 380 }: { leadId: number; onSent?: () => void; height?: number }) {
  const toast = useToast();
  const d = useFetch(() => api<{ messages: Msg[]; window_open: boolean; configured: boolean }>(`/whatsapp/leads/${leadId}/messages/`), [leadId]);
  const tpls = useFetch(() => api<Tpl[]>("/whatsapp/templates/"), []);
  const [text, setText] = useState("");
  const [tpl, setTpl] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { const t = setInterval(d.reload, 8000); return () => clearInterval(t); }, [d.reload]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [d.data?.messages.length]);

  async function send(e: FormEvent) {
    e.preventDefault();
    const win = d.data?.window_open;
    if (win ? !text.trim() : !tpl) return;
    setBusy(true);
    try {
      await api(`/whatsapp/leads/${leadId}/messages/`, { method: "POST", body: win && !tpl ? { text } : { template: Number(tpl) } });
      setText(""); setTpl(""); d.reload(); onSent?.();
    } catch (x: any) { toast(x.message, "err"); } finally { setBusy(false); }
  }

  if (!d.data) return d.error ? <Empty title="Chat unavailable" hint={d.error} /> : <SkelRows n={4} />;
  const { messages, window_open, configured } = d.data;
  const chosen = (tpls.data ?? []).find((t) => String(t.id) === tpl);

  return (
    <div>
      <div className="chat" style={{ height }}>
        {messages.length === 0 && <Empty icon={<MessageCircle size={24} />} title="No messages yet" hint="Replies from the customer appear here instantly." />}
        {messages.map((m) => (
          <div key={m.id} className={`bubble ${m.direction}`}>
            {m.direction === "out" && <div className="b-who">{m.automated ? <><Bot size={11} /> Automated</> : m.sent_by_name}</div>}
            {m.template_name && <div className="b-tpl">Template · {m.template_name}</div>}
            <div className="b-body">{m.body}</div>
            <div className="b-meta">{fmtDateTime(m.created_at)} {m.direction === "out" && <Tick s={m.state} />}</div>
            {m.error && <div className="err-text small">{m.error}</div>}
          </div>
        ))}
        <div ref={end} />
      </div>
      <form className="chat-compose" onSubmit={send}>
        {!configured && <p className="err-text small" style={{ margin: 0 }}>WhatsApp is not connected yet. An admin can set it up under Automation &amp; setup.</p>}
        {configured && !window_open && <p className="muted small" style={{ margin: 0 }}>The 24-hour reply window is closed. WhatsApp only allows a pre-approved template message now. Once the customer replies, you can chat freely.</p>}
        <div className="row" style={{ alignItems: "flex-end" }}>
          {window_open ? (
            <textarea rows={2} className="grow" placeholder="Type a message…" value={text} maxLength={1500} onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
          ) : (
            <select className="grow" value={tpl} onChange={(e) => setTpl(e.target.value)} aria-label="Template"><option value="">Choose a template…</option>{(tpls.data ?? []).map((t) => <option key={t.id} value={t.id}>{t.label || t.name}</option>)}</select>
          )}
          <button className="btn" disabled={busy || !configured || (window_open ? !text.trim() : !tpl)}><Send size={15} /> Send</button>
        </div>
        {!window_open && chosen && <div className="tag" style={{ display: "block", whiteSpace: "pre-wrap", fontWeight: 400 }}>{chosen.body}</div>}
      </form>
    </div>
  );
}
