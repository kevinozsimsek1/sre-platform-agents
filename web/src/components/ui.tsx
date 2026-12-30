import React, { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, Loader2, RefreshCw } from "lucide-react";
import { ago } from "../lib/format";

export type Tone = "crit" | "warn" | "good" | "mute" | "accent";

const TONE: Record<Tone, string> = {
  crit: "bg-crit-soft text-crit",
  warn: "bg-warn-soft text-warn",
  good: "bg-good-soft text-good",
  mute: "bg-edge-soft text-ink-2",
  accent: "bg-accent-soft text-accent",
};

export function Pill({ tone, children, title }: { tone: Tone; children: ReactNode; title?: string }) {
  return (
    <span title={title} className={`inline-flex w-fit shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-2xs font-semibold ${TONE[tone]}`}>
      <span className="size-1.5 rounded-full bg-current" aria-hidden />
      {children}
    </span>
  );
}

export function Severity({ value }: { value?: string | null }) {
  if (value === "critical") return <Pill tone="crit">critical</Pill>;
  if (value === "warning") return <Pill tone="warn">warning</Pill>;
  return <Pill tone="mute">{value || "—"}</Pill>;
}

export const FINDING: Record<string, { label: string; tone: Tone }> = {
  broken: { label: "Bozuk", tone: "crit" },
  nodata: { label: "Veri yok", tone: "warn" },
  flapping: { label: "Dalgalı", tone: "warn" },
  scheduled: { label: "Zamanlı", tone: "warn" },
  duplicate: { label: "Kopya", tone: "warn" },
  long_open: { label: "Uzun süredir açık", tone: "warn" },
  severity: { label: "Seviye uyumsuz", tone: "mute" },
  copy: { label: "Kopya adı", tone: "mute" },
  offhours: { label: "Mesai dışı", tone: "mute" },
  paused: { label: "Duraklatılmış", tone: "mute" },
};

export function FindingPill({ code }: { code: string }) {
  const f = FINDING[code] ?? { label: code, tone: "mute" as Tone };
  return <Pill tone={f.tone}>{f.label}</Pill>;
}

/** Bir rakamın yanındaki ⓘ: basınca "bu nasıl hesaplandı" açıklaması açılır.
 *  Kutu `fixed` konumlanır; tablo gibi yatay kaydırmalı kapsayıcılar içinde kırpılmaması
 *  ve dar ekranda taşmaması için konumu düğmenin yerine göre hesaplanıp ekrana sığdırılır. */
export function Info({ title, children, align = "left" }: { title: string; children: ReactNode; align?: "left" | "right" }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ left: number; top: number; width: number } | null>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const box = useRef<HTMLDivElement>(null);

  const place = useCallback(() => {
    const b = btn.current?.getBoundingClientRect();
    const el = box.current;
    if (!b || !el) return;
    const pad = 12;
    const width = Math.min(360, window.innerWidth - pad * 2);
    /* Yüksekliği ölçmeden önce genişliği uygula: aksi halde kutu varsayılan
       genişlikte ölçülür, yukarı açılan kutunun üst kenarı kayar. */
    el.style.width = `${width}px`;
    const h = el.offsetHeight;
    let left = align === "right" ? b.right - width : b.left;
    left = Math.min(Math.max(pad, left), window.innerWidth - width - pad);
    const below = window.innerHeight - b.bottom;
    const top = below > h + pad ? b.bottom + 6 : Math.max(pad, b.top - h - 6);
    /* Aynı konuma tekrar yazmak ResizeObserver ile gereksiz render döngüsü kurar. */
    setPos((p) => (p && p.left === left && p.top === top && p.width === width ? p : { left, top, width }));
  }, [align]);

  /* Boyamadan önce yerleştir: kutu bir kare ekran dışında görünüp yerine atlamasın. */
  useLayoutEffect(() => {
    if (open) place();
  }, [open, place]);

  useEffect(() => {
    if (!open) return;
    /* İçerik sonradan akarsa (yazı tipi yüklenmesi, satır kaydırma) yeniden ölç. */
    const ro = new ResizeObserver(() => place());
    if (box.current) ro.observe(box.current);
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!box.current?.contains(t) && !btn.current?.contains(t)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      ro.disconnect();
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open, place]);

  return (
    <>
      <button ref={btn} type="button" aria-expanded={open} aria-label={`${title} — nasıl hesaplandı`}
        onClick={() => setOpen((v) => !v)}
        className={`grid size-[18px] shrink-0 place-items-center rounded-full border text-2xs font-semibold ${open ? "border-accent bg-accent text-white" : "border-edge text-ink-3 hover:border-accent hover:text-accent"}`}>
        i
      </button>
      {open && (
        <div ref={box} role="dialog" aria-label={title}
          style={{ left: pos?.left ?? 0, top: pos?.top ?? 0, width: pos?.width ?? 320,
                   visibility: pos ? "visible" : "hidden" }}
          className="fixed z-50 flex flex-col gap-2 rounded-lg border border-edge bg-panel p-3.5 text-left font-sans text-sm font-normal tracking-normal normal-case shadow-2xl">
          <span className="text-sm font-semibold text-ink">{title}</span>
          <span className="leading-relaxed text-ink-2">{children}</span>
          <button type="button" onClick={() => setOpen(false)} className="w-fit text-sm font-medium text-accent">Kapat</button>
        </div>
      )}
    </>
  );
}

export function Panel({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`min-w-0 rounded-lg border border-edge bg-panel shadow-xs ${className}`}>{children}</div>;
}

export function PageHeader({ eyebrow, title, children, actions }: { eyebrow?: ReactNode; title: ReactNode; children?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="flex flex-col gap-3 border-b border-edge pb-6">
      {eyebrow && <div className="text-xs font-semibold tracking-wider text-ink-3 uppercase">{eyebrow}</div>}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h1 className="min-w-0 text-2xl leading-tight font-bold tracking-tight">{title}</h1>
        {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
      </div>
      {children}
    </header>
  );
}

export function Section({ title, children, aside }: { title: ReactNode; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="flex flex-col gap-3.5">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-edge-soft pb-2">
        <h2 className="text-lg leading-tight font-semibold tracking-tight">{title}</h2>
        {aside && <div className="text-sm text-ink-2">{aside}</div>}
      </div>
      {children}
    </section>
  );
}

export function Stat({ value, label, tone, hint }: { value: ReactNode; label: ReactNode; tone?: "crit" | "warn" | "good"; hint?: ReactNode }) {
  const color = tone === "crit" ? "text-crit" : tone === "warn" ? "text-warn" : tone === "good" ? "text-good" : "text-ink";
  const rail = tone === "crit" ? "bg-crit" : tone === "warn" ? "bg-warn" : tone === "good" ? "bg-good" : "bg-edge";
  return (
    <Panel className="relative flex h-full flex-col gap-0.5 overflow-hidden py-3.5 pr-4 pl-4.5 transition group-hover:border-edge-strong group-hover:shadow-sm">
      <span className={`absolute inset-y-0 left-0 w-1 ${rail}`} aria-hidden />
      <span className={`text-2xl leading-none font-semibold tracking-tight tabular-nums ${color}`}>{value}</span>
      <span className="pt-1.5 text-sm leading-snug font-medium text-ink-2">{label}</span>
      {hint && <span className="text-xs leading-snug text-ink-3">{hint}</span>}
    </Panel>
  );
}

/** Düğme dili tek yerde. Varyantlar bilerek az: birincil eylem, ikincil eylem,
 *  sessiz (araç çubuğu) ve yıkıcı. Her sayfada kendi düğmesini kuran kod,
 *  arayüzü dağınık gösteren ikinci büyük sebepti. */
const BTN: Record<string, string> = {
  primary: "bg-accent text-accent-ink shadow-xs hover:brightness-110",
  secondary: "border border-edge bg-panel text-ink-2 shadow-xs hover:border-edge-strong hover:text-ink",
  ghost: "text-ink-2 hover:bg-sunken hover:text-ink",
  danger: "bg-crit text-white shadow-xs hover:brightness-110",
  good: "bg-good text-white shadow-xs hover:brightness-110",
};
const BTN_SIZE: Record<string, string> = {
  sm: "gap-1.5 px-2.5 py-1.5 text-xs",
  md: "gap-2 px-3 py-1.5 text-sm",
};

export function Button({
  variant = "secondary", size = "md", className = "", ...rest
}: { variant?: keyof typeof BTN; size?: keyof typeof BTN_SIZE } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...rest}
      className={`inline-flex items-center justify-center rounded-md font-medium whitespace-nowrap transition disabled:cursor-not-allowed disabled:opacity-55 ${BTN[variant]} ${BTN_SIZE[size]} ${className}`}
    />
  );
}

/** Çerçevesiz metin eylemi: "tümünü göster", "ayrıntı", satır açma.
 *  Button'dan ayrı, çünkü bunlara dolgu vermek akış içindeki hizayı bozuyor. */
export function TextButton({
  tone = "accent", className = "", ...rest
}: { tone?: "accent" | "muted" } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  const c = tone === "accent" ? "text-accent hover:underline" : "text-ink-3 hover:text-ink";
  return (
    <button
      type="button"
      {...rest}
      className={`inline-flex w-fit items-center gap-1 text-sm font-medium transition-colors disabled:opacity-55 ${c} ${className}`}
    />
  );
}

export function Code({ children }: { children: ReactNode }) {
  return <code className="rounded bg-edge-soft px-1.5 py-px font-mono text-[0.86em] break-words">{children}</code>;
}

/** Sayfa yüklenirken sayfanın iskeletini gösterir; inline=true ise küçük bir yükleniyor satırı. */
export function Loading({ label = "Yükleniyor", inline = false }: { label?: string; inline?: boolean }) {
  if (inline) {
    return (
      <div className="flex items-center gap-2 py-4 text-sm text-ink-3" role="status">
        <Loader2 size={16} className="animate-spin" /> {label}…
      </div>
    );
  }
  const block = "rounded-lg bg-edge-soft";
  return (
    <div className="flex flex-col gap-8" role="status" aria-label={label}>
      <div className="flex flex-col gap-3 border-b border-edge pb-6 motion-safe:animate-pulse">
        <div className={`${block} h-3 w-28`} />
        <div className={`${block} h-7 w-72`} />
        <div className={`${block} h-4 w-full max-w-xl`} />
      </div>
      <div className="grid grid-cols-2 gap-3 motion-safe:animate-pulse lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => <div key={i} className={`${block} h-24`} />)}
      </div>
      <div className="grid gap-4 motion-safe:animate-pulse lg:grid-cols-2">
        <div className={`${block} h-56`} /><div className={`${block} h-56`} />
      </div>
      <p className="flex items-center gap-2 text-sm text-ink-3"><Loader2 size={14} className="animate-spin" /> {label}…</p>
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <Panel className="flex items-start gap-3 border-crit/40 p-4 text-sm">
      <AlertTriangle size={18} className="mt-0.5 shrink-0 text-crit" />
      <div className="flex min-w-0 flex-col gap-1">
        <span className="font-medium">Veri alınamadı</span>
        <span className="break-words text-ink-2">{msg}</span>
        {onRetry && (
          <button type="button" onClick={onRetry} className="mt-1 w-fit text-sm font-medium text-accent">Tekrar dene</button>
        )}
      </div>
    </Panel>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-dashed border-edge bg-sunken/60 px-4 py-7 text-center text-sm text-ink-3">{children}</div>;
}

export function Freshness({ at, onRefresh, busy }: { at?: number; onRefresh: () => void; busy?: boolean }) {
  return (
    <button
      type="button"
      onClick={onRefresh}
      disabled={busy}
      className="inline-flex items-center gap-1.5 rounded-md border border-edge bg-panel px-2.5 py-1.5 text-xs font-medium text-ink-2 shadow-xs transition-colors hover:border-edge-strong hover:text-ink disabled:opacity-60"
      title="Grafana'dan yeniden çek"
    >
      <RefreshCw size={13} className={busy ? "animate-spin" : ""} />
      {at ? `Güncellendi: ${ago(at)}` : "Yenile"}
    </button>
  );
}

export function Bar({ value, tone = "accent", max = 1 }: { value: number; tone?: "accent" | "crit" | "warn" | "good"; max?: number }) {
  const w = Math.max(0, Math.min(1, value / max)) * 100;
  const c = { accent: "bg-accent", crit: "bg-crit", warn: "bg-warn", good: "bg-good" }[tone];
  return (
    <span className="inline-block h-1.5 w-full min-w-10 overflow-hidden rounded-full bg-edge-soft align-middle">
      <span className={`block h-full rounded-full ${c}`} style={{ width: `${w}%` }} />
    </span>
  );
}

export const th = "px-3.5 py-2.5 text-left text-2xs font-semibold tracking-wider text-ink-3 uppercase whitespace-nowrap";
export const thr = th.replace("text-left", "text-right");
export const td = "px-3.5 py-2.5 align-top";
export const tdn = "px-3.5 py-2.5 text-right font-mono text-sm tabular-nums whitespace-nowrap align-top";

/** Satır ayırıcılı, başlığı yapışkan tablo gövdesi. Uzun listede sütun adı kaybolmasın diye. */
export const table = "w-full border-collapse text-sm";
export const tbody = "divide-y divide-edge-soft";
export const trh = "transition-colors hover:bg-sunken";
