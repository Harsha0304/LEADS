import { CSSProperties, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check, X } from "lucide-react";
import type { Step } from "./guide";

const PAD = 6;
const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), Math.max(lo, hi));
const present = (sel?: string) => {
  if (!sel) return true;
  const el = document.querySelector(sel);
  return !!el && el.getClientRects().length > 0; // display:none (e.g. hidden on small screens) has no boxes
};

/** Spotlight tour: dims the page, highlights one element at a time and explains it.
 *  `setMenu` lets it open the mobile sidebar drawer while it talks about sidebar items. */
export default function Tour({ steps: all, onClose, setMenu }: { steps: Step[]; onClose: () => void; setMenu: (open: boolean) => void }) {
  const [steps] = useState(() => all.filter((s) => present(s.target))); // skip steps whose target isn't on this screen
  const [i, setI] = useState(0);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const [vp, setVp] = useState({ w: window.innerWidth, h: window.innerHeight });
  const [cardH, setCardH] = useState(240);
  const [edge, setEdge] = useState(0); // right edge of the sidebar, so cards about sidebar items sit beside it, not on top of it
  const card = useRef<HTMLDivElement>(null);
  const nextBtn = useRef<HTMLButtonElement>(null);
  const step = steps[i];
  const last = i === steps.length - 1;
  const small = vp.w <= 900;

  const go = useCallback((d: number) => setI((n) => Math.min(steps.length - 1, Math.max(0, n + d))), [steps.length]);

  // Point the spotlight at this step's element (re-measured while the mobile drawer slides in, and on resize/scroll).
  useEffect(() => {
    let alive = true;
    setMenu(!!step.target && !!step.nav && window.matchMedia("(max-width: 900px)").matches);
    const measure = (scroll: boolean) => {
      if (!alive) return;
      setVp({ w: window.innerWidth, h: window.innerHeight });
      setEdge(step.nav ? (document.querySelector(".sidebar") as HTMLElement | null)?.getBoundingClientRect().right ?? 0 : 0);
      const el = step.target ? (document.querySelector(step.target) as HTMLElement | null) : null;
      if (!el) { setRect(null); return; }
      if (scroll) el.scrollIntoView({ block: "nearest", inline: "nearest" });
      const r = el.getBoundingClientRect();
      setRect(r.width > 0 && r.height > 0 ? r : null);
    };
    measure(true);
    const timers = [80, 220, 450].map((ms) => setTimeout(() => measure(true), ms));
    const again = () => measure(false);
    window.addEventListener("resize", again);
    window.addEventListener("scroll", again, true);
    return () => { alive = false; timers.forEach(clearTimeout); window.removeEventListener("resize", again); window.removeEventListener("scroll", again, true); };
  }, [step, setMenu]);

  useLayoutEffect(() => { if (card.current) setCardH(card.current.offsetHeight); }, [i, rect, vp.w]);
  useEffect(() => { nextBtn.current?.focus({ preventScroll: true }); }, [i]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); onClose(); }
      else if (e.key === "ArrowRight") { e.preventDefault(); if (last) onClose(); else go(1); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); go(-1); }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [go, last, onClose]);

  const W = Math.min(380, vp.w - 24);
  let pos: CSSProperties;
  if (!rect) pos = { width: W, left: Math.max(12, (vp.w - W) / 2), top: Math.max(12, (vp.h - cardH) / 2) };
  else if (small) { // phones/tablets: full-width card on whichever side of the screen the highlighted item is not
    const upper = rect.top + rect.height / 2 < vp.h / 2;
    pos = { left: 12, right: 12, top: upper ? clamp(rect.bottom + PAD + 12, 12, vp.h - cardH - 12) : clamp(rect.top - PAD - 12 - cardH, 12, vp.h - cardH - 12) };
  } else if (rect.left < vp.w * 0.3) { // sidebar item: card to its right
    pos = { width: W, left: Math.min(Math.max(rect.right, edge) + PAD + 14, vp.w - W - 12), top: clamp(rect.top + rect.height / 2 - cardH / 2, 12, vp.h - cardH - 12) };
  } else { // top bar item: card underneath
    pos = { width: W, left: clamp(rect.left + rect.width / 2 - W / 2, 12, vp.w - W - 12), top: clamp(rect.bottom + PAD + 12, 12, vp.h - cardH - 12) };
  }

  const items = step.id === "done" ? step.todo : step.todo?.slice(0, 2);
  const List = step.id === "done" ? "ol" : "ul";
  return (
    <div className="tour" role="dialog" aria-modal="true" aria-label="Guided tour">
      {rect
        ? <div className="tour-spot" style={{ left: rect.left - PAD, top: rect.top - PAD + 2, width: rect.width + PAD * 2, height: rect.height + PAD * 2 - 4 }} />
        : <div className="tour-dim" />}
      <div className="tour-card" ref={card} style={pos} aria-live="polite">
        <div className="tour-top">
          <span className="tour-ic" aria-hidden>{step.icon}</span>
          <span className="tour-count">Step {i + 1} of {steps.length}</span>
          <button className="btn ghost icon" onClick={onClose} aria-label="Close tour" title="Close (Esc)"><X size={16} /></button>
        </div>
        <h3>{step.title}</h3>
        <p>{step.text}</p>
        {!!items?.length && <List className="tour-todo">{items.map((t) => <li key={t}>{t}</li>)}</List>}
        <div className="tour-bar" aria-hidden><i style={{ width: `${((i + 1) / steps.length) * 100}%` }} /></div>
        <div className="tour-actions">
          <button className="linklike" style={{ color: "var(--muted)", fontWeight: 500 }} onClick={onClose}>Skip tour</button>
          <span className="grow" />
          {i > 0 && <button className="btn secondary sm" onClick={() => go(-1)}><ArrowLeft size={14} /> Back</button>}
          <button className="btn sm" ref={nextBtn} onClick={() => (last ? onClose() : go(1))}>{last ? <><Check size={14} /> Done</> : <>Next <ArrowRight size={14} /></>}</button>
        </div>
      </div>
    </div>
  );
}
