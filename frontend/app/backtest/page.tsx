"use client";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Bar, BarChart, CartesianGrid, ErrorBar, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PageHeader } from "@/components/Shell";
import { C } from "@/components/charts";
import { Card, ErrorBox, LotteryPicker, NoData, Note, Stat } from "@/components/ui";
import { api, fmtBRL, fmtInt, fmtNum, fmtPct, useApi } from "@/lib/api";
import { useLottery } from "@/lib/lottery";

export default function Page() { return <Suspense><Backtest /></Suspense>; }

function Backtest() {
  const { slug, current } = useLottery();
  const params = useSearchParams();
  const strategies = useApi<Record<string, { name: string }>>("/strategies");
  const [sel, setSel] = useState<string[]>(["historica", "par_impar", "faixas", "diversificacao", "cobertura", "hibrida"]);
  const [cfg, setCfg] = useState({ n_games: 10, test_contests: 100, repetitions: 2, train_window: "", seed: 12345 });
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const has = (current?.stored_contests || 0) > 0;

  useEffect(() => {
    const id = params.get("id");
    if (id) api(`/backtests/${id}`).then(setRes).catch((e) => setErr(e.message));
  }, [params]);

  const run = async () => {
    setBusy(true); setErr(null);
    try {
      setRes(await api("/backtest", { method: "POST", json: { lottery: slug, strategies: sel, n_games: cfg.n_games, test_contests: cfg.test_contests,
        repetitions: cfg.repetitions, seed: cfg.seed, ...(cfg.train_window ? { train_window: parseInt(cfg.train_window, 10) } : {}) } }));
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  const rows = res ? Object.entries(res.strategies).map(([k, v]: any) => ({ key: k, ...v,
    ci: v.mean_hits_ci95 })) : [];

  return (
    <div>
      <PageHeader title="Backtesting & Validação" subtitle="Validação temporal walk-forward: cada concurso é testado apenas com dados anteriores a ele, contra o resultado e o rateio oficiais. Toda estratégia é comparada à geração uniforme e à média teórica exata." />
      <div className="mb-4"><LotteryPicker /></div>
      {current && !has ? <NoData name={current.name} /> : (
        <div className="grid grid-cols-1 xl:grid-cols-[320px_1fr] gap-4 items-start">
          <Card title="Configuração">
            <div className="space-y-3">
              <div>
                <div className="label mb-1.5">Estratégias (a uniforme é sempre incluída)</div>
                <div className="space-y-1">
                  {strategies.data && Object.entries(strategies.data).filter(([k]) => k !== "uniforme").map(([k, v]) => (
                    <label key={k} className="flex items-center gap-2 text-sm cursor-pointer">
                      <input type="checkbox" className="accent-[#d4af37]" checked={sel.includes(k)} onChange={(e) => setSel(e.target.checked ? [...sel, k] : sel.filter((x) => x !== k))} />{v.name}
                    </label>
                  ))}
                </div>
              </div>
              {([["n_games", "Jogos por concurso", 1, 50], ["test_contests", "Concursos testados", 10, 500], ["repetitions", "Repetições (sementes)", 1, 10]] as const).map(([k, l, mn, mx]) => (
                <label key={k} className="block"><span className="label block mb-1">{l} ({mn}–{mx})</span>
                  <input className="input num" type="number" min={mn} max={mx} value={cfg[k]} onChange={(e) => setCfg({ ...cfg, [k]: parseInt(e.target.value || "1", 10) })} /></label>
              ))}
              <label className="block"><span className="label block mb-1">Janela de treino (opcional)</span>
                <input className="input num" placeholder="todo o passado" value={cfg.train_window} onChange={(e) => setCfg({ ...cfg, train_window: e.target.value.replace(/\D/g, "") })} /></label>
              <button className="btn btn-gold w-full justify-center" onClick={run} disabled={busy}>{busy ? "Executando backtest…" : "Executar backtesting"}</button>
              <p className="text-[11px] text-muted">Pode levar de segundos a alguns minutos conforme a configuração.</p>
            </div>
          </Card>

          <div className="space-y-4 min-w-0">
            {err && <ErrorBox message={err} />}
            {!res && !err && <div className="card p-8 text-center text-sm text-muted">Execute um backtesting para comparar as estratégias com a geração uniforme.</div>}
            {res && <>
              <div className={`card p-4 border-l-4 ${Object.values(res.strategies).some((s: any) => s.significant) ? "border-l-gold" : "border-l-blue"}`}>
                <div className="label mb-1">Conclusão</div><p className="text-sm">{res.conclusion}</p>
              </div>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                <Stat label="Concursos testados" value={`${res.test_range.from}–${res.test_range.to}`} hint={`${res.test_range.n} concursos · ${res.params.repetitions} repetição(ões)`} />
                <Stat label="Média teórica de acertos" value={fmtNum(res.theoretical_mean_hits, 3)} hint={`desvio ${fmtNum(res.theoretical_std_hits, 3)}`} accent />
                <Stat label="Custo por jogo" value={fmtBRL(res.cost_per_game)} hint={`${res.params.n_games} jogos/concurso`} />
                <Stat label="Tempo de execução" value={`${fmtNum(res.elapsed_seconds, 1)}s`} hint={`dados até ${res.data_until_contest}`} />
              </div>
              <Card title="Média de acertos por jogo" subtitle="Barras = média observada (IC 95% calculado por concurso) · linha azul tracejada = valor teórico exato">
                <div style={{ height: 300 }} role="img" aria-label="Média de acertos por estratégia">
                  <ResponsiveContainer>
                    <BarChart data={rows} margin={{ top: 10, right: 8, left: -8, bottom: 0 }}>
                      <CartesianGrid stroke={C.grid} vertical={false} />
                      <XAxis dataKey="name" stroke={C.axis} fontSize={10} tickLine={false} interval={0} angle={-25} textAnchor="end" height={64} />
                      <YAxis stroke={C.axis} fontSize={11} tickLine={false} domain={[(d: number) => Math.max(0, d - 0.3), (d: number) => d + 0.2]} tickFormatter={(v) => v.toFixed(2)} />
                      <Tooltip contentStyle={{ background: "#0d0f14", border: "1px solid #2b3040", borderRadius: 10, fontSize: 12 }} formatter={(v: any) => [fmtNum(v, 4), "Média"]} />
                      <ReferenceLine y={res.theoretical_mean_hits} stroke={C.blue} strokeDasharray="4 4" />
                      <Bar dataKey="mean_hits" fill={C.gold} radius={[4, 4, 0, 0]}><ErrorBar dataKey="ci" stroke={C.text} width={6} /></Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </Card>
              <Card title="Comparativo detalhado">
                <div className="overflow-x-auto"><table className="data min-w-[760px]">
                  <thead><tr><th>Estratégia</th><th className="text-right">Média</th><th className="text-right">p vs teoria</th><th className="text-right">p vs uniforme (Bonf.)</th><th className="text-right">Concursos c/ prêmio</th><th className="text-right">Custo</th><th className="text-right">Retorno</th><th className="text-right">ROI</th></tr></thead>
                  <tbody>{rows.map((r: any) => (
                    <tr key={r.key}><td>{r.name}{r.key === "uniforme" && <span className="text-xs text-muted"> (base)</span>}</td>
                      <td className="num text-right">{fmtNum(r.mean_hits, 4)}</td><td className="num text-right">{fmtNum(r.p_vs_theory, 3)}</td>
                      <td className={`num text-right ${r.significant ? "text-gold" : ""}`}>{r.p_vs_uniform_bonferroni != null ? fmtNum(r.p_vs_uniform_bonferroni, 3) : "—"}</td>
                      <td className="num text-right">{fmtPct(r.contest_prize_rate)}</td><td className="num text-right">{fmtBRL(r.total_cost)}</td>
                      <td className="num text-right">{fmtBRL(r.total_payout)}{r.unvalued_prizes > 0 && <span className="text-gold" title="Faixas acumuladas sem valor observável"> +{r.unvalued_prizes}*</span>}</td>
                      <td className={`num text-right ${r.roi >= 0 ? "text-good" : "text-bad"}`}>{fmtPct(r.roi)}</td></tr>))}
                  </tbody></table></div>
              </Card>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <Card title="Diagnóstico de overfitting">
                  <table className="data"><tbody>
                    <tr><td>Melhor na 1ª metade</td><td className="text-right">{res.strategies[res.overfitting.best_in_first_half].name}</td></tr>
                    <tr><td>Posição dela na 2ª metade</td><td className="num text-right">{res.overfitting.its_rank_in_second_half}º de {res.overfitting.n_strategies}</td></tr>
                    <tr><td>Média 1ª → 2ª metade</td><td className="num text-right">{fmtNum(res.overfitting.first_half_mean, 3)} → {fmtNum(res.overfitting.second_half_mean, 3)}</td></tr>
                  </tbody></table>
                  <div className="mt-3"><Note>{res.overfitting.interpretation}</Note></div>
                </Card>
                <Card title="Metodologia">
                  <ul className="text-xs text-muted space-y-1.5 list-disc pl-4">{res.methodology.map((m: string, i: number) => <li key={i}>{m}</li>)}</ul>
                </Card>
              </div>
              <Card title="Distribuição de acertos">
                <div className="overflow-x-auto"><table className="data">
                  <thead><tr><th>Estratégia</th>{Array.from(new Set(rows.flatMap((r: any) => Object.keys(r.hits_distribution)))).sort((a, b) => +a - +b).map((h) => <th key={h} className="text-right">{h}</th>)}</tr></thead>
                  <tbody>{rows.map((r: any) => { const keys = Array.from(new Set(rows.flatMap((x: any) => Object.keys(x.hits_distribution)))).sort((a, b) => +a - +b);
                    return <tr key={r.key}><td>{r.name}</td>{keys.map((h) => <td key={h} className="num text-right">{fmtInt(r.hits_distribution[h] || 0)}</td>)}</tr>; })}</tbody>
                </table></div>
              </Card>
            </>}
          </div>
        </div>
      )}
    </div>
  );
}
