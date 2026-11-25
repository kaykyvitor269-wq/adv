"use client";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useApi } from "./api";

export type Lottery = {
  slug: string; name: string; min_number: number; max_number: number; universe: number; draw_size: number;
  bet_min: number; bet_max: number; price: number; price_reference: string; color: string; draws_per_contest: number;
  grid_cols: number; total_combinations: number; stored_contests: number; last_contest: number | null;
  last_draw_date: string | null; extra: null | { name: string; universe: number; draw: number; bet_min: number; bet_max: number };
  tiers: { hits: number; label: string; faixa: number }[]; notes: string[];
  last_sync: null | { status: string; started_at: string; finished_at: string | null; latest_official: number | null; message: string | null; source: string };
};

type Ctx = { lotteries: Lottery[]; slug: string; setSlug: (s: string) => void; current?: Lottery; error: string | null; loading: boolean; reload: () => void };
const LCtx = createContext<Ctx>({ lotteries: [], slug: "lotofacil", setSlug: () => {}, error: null, loading: true, reload: () => {} });

export function LotteryProvider({ children }: { children: ReactNode }) {
  const { data, error, loading, reload } = useApi<Lottery[]>("/lotteries");
  const [slug, setSlugState] = useState("lotofacil");
  useEffect(() => { try { const s = localStorage.getItem("lotomind_lottery"); if (s) setSlugState(s); } catch {} }, []);
  const setSlug = (s: string) => { setSlugState(s); try { localStorage.setItem("lotomind_lottery", s); } catch {} };
  const lotteries = data || [];
  return <LCtx.Provider value={{ lotteries, slug, setSlug, current: lotteries.find((l) => l.slug === slug), error, loading, reload }}>{children}</LCtx.Provider>;
}
export const useLottery = () => useContext(LCtx);
