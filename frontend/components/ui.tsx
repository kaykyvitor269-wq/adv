"use client";
import type { ReactNode } from "react";
import { pad } from "@/lib/api";
import { useLottery } from "@/lib/lottery";

export function Card({ title, subtitle, right, children, className = "" }: { title?: ReactNode; subtitle?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card p-4 md:p-5 fade-in min-w-0 ${className}`}>
      {(title || right) && (
        <header className="flex items-start justify-between gap-3 mb-3">
          <div className="min-w-0">
            {title && <h2 className="text-[15px] font-semibold text-text">{title}</h2>}
            {subtitle && <p className="text-xs text-muted mt-0.5">{subtitle}</p>}
          </div>
          {right}
        </header>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, hint, accent }: { label: string; value: ReactNode; hint?: ReactNode; accent?: boolean }) {
  return (
    <div className="card p-4 fade-in min-w-0">
      <div className="label">{label}</div>
      <div className={`num text-2xl font-semibold mt-1 truncate ${accent ? "text-gold" : "text-text"}`}>{value}</div>
      {hint && <div className="text-xs text-muted mt-1">{hint}</div>}
    </div>
  );
}

export function Balls({ numbers, highlight, gold }: { numbers: number[]; highlight?: number[]; gold?: boolean }) {
  const h = new Set(highlight || []);
  return (
    <div className="flex flex-wrap gap-1.5">
      {numbers.map((n) => <span key={n} className={`ball ${gold || h.has(n) ? "gold" : ""}`}>{pad(n)}</span>)}
    </div>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return <div className="space-y-2">{Array.from({ length: rows }).map((_, i) => <div key={i} className="skeleton h-5" />)}</div>;
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="rounded-lg border border-bad/40 bg-bad/10 p-3 text-sm text-[#f3b0a5] flex items-start justify-between gap-3">
      <span>⚠ {message}</span>
      {onRetry && <button className="btn btn-ghost !py-1 !px-2 text-xs" onClick={onRetry}>Tentar novamente</button>}
    </div>
  );
}

export function Note({ children }: { children: ReactNode }) {
  return <p className="text-xs text-muted leading-relaxed border-l-2 border-blue/60 pl-3">{children}</p>;
}

export function LotteryPicker() {
  const { lotteries, slug, setSlug } = useLottery();
  return (
    <div className="flex gap-2 overflow-x-auto pb-1 -mx-1 px-1" role="tablist" aria-label="Modalidade">
      {lotteries.map((l) => (
        <button key={l.slug} role="tab" aria-selected={slug === l.slug} onClick={() => setSlug(l.slug)}
          className={`shrink-0 px-3 py-1.5 rounded-full text-sm border transition-all ${slug === l.slug ? "border-gold text-gold bg-gold/10" : "border-line text-muted hover:text-text"}`}>
          <span className="inline-block w-2 h-2 rounded-full mr-2 align-middle" style={{ background: l.color }} />
          {l.name}
        </button>
      ))}
    </div>
  );
}

export function NoData({ name }: { name?: string }) {
  return (
    <div className="card p-6 text-sm text-muted">
      Ainda não há concursos oficiais de <b className="text-text">{name}</b> armazenados. O sistema não exibe dados inventados:
      aguarde a sincronização automática com a Caixa ou acompanhe em <a href="/dados" className="text-gold underline">Dados & Coleta</a>.
    </div>
  );
}

export function Segmented<T extends string | number>({ value, options, onChange }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void }) {
  return (
    <div className="inline-flex rounded-lg border border-line p-0.5 bg-ink flex-wrap">
      {options.map((o) => (
        <button key={String(o.value)} onClick={() => onChange(o.value)}
          className={`px-2.5 py-1 text-xs rounded-md transition ${value === o.value ? "bg-panel2 text-gold" : "text-muted hover:text-text"}`}>{o.label}</button>
      ))}
    </div>
  );
}
