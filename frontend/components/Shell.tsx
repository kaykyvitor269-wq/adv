"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { fmtDateTime } from "@/lib/api";
import { useLottery } from "@/lib/lottery";

const NAV = [
  { href: "/", label: "Painel", icon: "◧" },
  { href: "/estatisticas", label: "Estatísticas", icon: "▤" },
  { href: "/gerador", label: "Gerador", icon: "✦" },
  { href: "/backtest", label: "Backtesting", icon: "⟲" },
  { href: "/inteligencia", label: "Central de Inteligência", icon: "◉" },
  { href: "/favoritos", label: "Favoritos", icon: "★" },
  { href: "/dados", label: "Dados & Coleta", icon: "⛁" },
];

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { lotteries } = useLottery();
  const lastSync = lotteries.map((l) => l.last_sync?.finished_at).filter(Boolean).sort().pop() as string | undefined;
  return (
    <div className="min-h-screen md:flex">
      <aside className="md:w-60 md:shrink-0 md:h-screen md:sticky md:top-0 border-b md:border-b-0 md:border-r border-line bg-[#0b0c10]">
        <div className="px-4 py-4 flex items-center gap-2">
          <div className="w-8 h-8 rounded-lg grid place-items-center bg-gradient-to-br from-[#e9c763] to-[#8a6a14] text-ink font-black">L</div>
          <div>
            <div className="font-bold tracking-tight">LotoMind <span className="text-gold">AI</span></div>
            <div className="text-[10px] text-muted uppercase tracking-widest">Inteligência Lotérica</div>
          </div>
        </div>
        <nav className="flex md:flex-col gap-1 px-2 pb-2 overflow-x-auto" aria-label="Principal">
          {NAV.map((n) => {
            const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
            return (
              <Link key={n.href} href={n.href}
                className={`shrink-0 flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm transition ${active ? "bg-gold/10 text-gold" : "text-muted hover:text-text hover:bg-white/5"}`}>
                <span className="w-4 text-center opacity-80">{n.icon}</span>{n.label}
              </Link>
            );
          })}
        </nav>
        <div className="hidden md:block absolute bottom-0 w-60 p-4 text-[11px] text-muted border-t border-line">
          <div className="flex items-center gap-2"><span className="w-1.5 h-1.5 rounded-full bg-good animate-pulse" />Fonte: API oficial Caixa</div>
          <div className="mt-1">Última coleta: {fmtDateTime(lastSync)}</div>
        </div>
      </aside>
      <main className="flex-1 min-w-0 px-4 md:px-8 py-5 md:py-7 max-w-[1400px]">{children}</main>
    </div>
  );
}

export function PageHeader({ title, subtitle, right }: { title: string; subtitle?: string; right?: ReactNode }) {
  return (
    <div className="flex flex-col md:flex-row md:items-end md:justify-between gap-3 mb-5">
      <div>
        <h1 className="text-2xl md:text-[28px] font-bold tracking-tight">{title}</h1>
        {subtitle && <p className="text-sm text-muted mt-1 max-w-3xl">{subtitle}</p>}
      </div>
      {right}
    </div>
  );
}
