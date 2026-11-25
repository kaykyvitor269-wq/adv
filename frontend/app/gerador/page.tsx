"use client";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { PageHeader } from "@/components/Shell";
import { Balls, Card, ErrorBox, LotteryPicker, Note, Stat } from "@/components/ui";
import { api, downloadPdf, fmtBRL, fmtInt, fmtNum, fmtPct, getToken, useApi } from "@/lib/api";
import { useLottery } from "@/lib/lottery";

const comb = (n: number, k: number) => { if (k < 0 || k > n) return 0; let r = 1; for (let i = 1; i <= k; i++) r = (r * (n - k + i)) / i; return Math.round(r); };

export default function Generator() {
  const { slug, current } = useLottery();
  const strategies = useApi<Record<string, { name: string; description: string }>>("/strategies");
  const [form, setForm] = useState({ strategy: "hibrida", k: 0, n_games: 10, budget: "", diversification: 0.6, extras: 2, seed: "", simulations: 100000 });
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<Record<number, string>>({});

  useEffect(() => { if (current) { setForm((f) => ({ ...f, k: current.bet_min, extras: current.extra?.bet_min || 0 })); setRes(null); setSaved({}); } }, [current?.slug]); // eslint-disable-line

  const cost = useMemo(() => {
    if (!current || !form.k) return 0;
    let n = comb(form.k, current.bet_min);
    if (current.slug === "maismilionaria") n *= comb(form.extras, 2);
    return n * current.price;
  }, [current, form.k, form.extras]);
  const budget = parseFloat(form.budget.replace(",", "."));
  const plannedGames = !isNaN(budget) && budget > 0 && cost ? Math.min(Math.floor(budget / cost), 500) : form.n_games;

  const submit = async () => {
    if (!current) return;
    setBusy(true); setErr(null); setSaved({});
    try {
      const body: any = { lottery: slug, strategy: form.strategy, numbers_per_game: form.k, diversification: form.diversification, simulations: form.simulations };
      if (!isNaN(budget) && budget > 0) { body.budget = budget; } else body.n_games = form.n_games;
      if (current.slug === "maismilionaria") body.extras_per_game = form.extras;
      if (form.seed) body.seed = parseInt(form.seed, 10);
      setRes(await api("/generate", { method: "POST", json: body }));
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  const save = async (i: number, g: any) => {
    if (!getToken()) { setSaved((s) => ({ ...s, [i]: "login" })); return; }
    try {
      await api("/favorites", { method: "POST", json: { lottery: res.lottery, numbers: g.numbers, extras: g.extras, strategy: res.strategy, generation_run_id: res.generation_run_id } });
      setSaved((s) => ({ ...s, [i]: "ok" }));
    } catch (e: any) { setSaved((s) => ({ ...s, [i]: e.message })); }
  };

  return (
    <div>
      <PageHeader title="Gerador Estratégico" subtitle="Monte uma carteira de jogos dentro do orçamento. As estratégias controlam distribuição, diversidade e cobertura — nenhuma torna um jogo mais provável que outro." />
      <div className="mb-4"><LotteryPicker /></div>
      <div className="grid grid-cols-1 xl:grid-cols-[360px_1fr] gap-4 items-start">
        <Card title="Parâmetros">
          {current && (
            <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
              <Field label="Estratégia">
                <select className="input" value={form.strategy} onChange={(e) => setForm({ ...form, strategy: e.target.value })}>
                  {strategies.data && Object.entries(strategies.data).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}
                </select>
                {strategies.data && <p className="text-xs text-muted mt-1.5">{strategies.data[form.strategy]?.description}</p>}
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label={`Dezenas por jogo (${current.bet_min}–${current.bet_max})`}>
                  <input className="input num" type="number" min={current.bet_min} max={current.bet_max} value={form.k}
                    disabled={current.bet_min === current.bet_max} onChange={(e) => setForm({ ...form, k: parseInt(e.target.value || "0", 10) })} />
                </Field>
                {current.slug === "maismilionaria" ? (
                  <Field label="Trevos (2–6)"><input className="input num" type="number" min={2} max={6} value={form.extras} onChange={(e) => setForm({ ...form, extras: parseInt(e.target.value || "2", 10) })} /></Field>
                ) : <div />}
                <Field label="Quantidade de jogos">
                  <input className="input num" type="number" min={1} max={500} value={form.n_games} onChange={(e) => setForm({ ...form, n_games: parseInt(e.target.value || "1", 10) })} disabled={!isNaN(budget) && budget > 0} />
                </Field>
                <Field label="Orçamento (R$, opcional)">
                  <input className="input num" inputMode="decimal" placeholder="ex.: 100" value={form.budget} onChange={(e) => setForm({ ...form, budget: e.target.value })} />
                </Field>
              </div>
              <Field label={`Nível de diversificação: ${Math.round(form.diversification * 100)}%`}>
                <input type="range" min={0} max={1} step={0.05} value={form.diversification} onChange={(e) => setForm({ ...form, diversification: parseFloat(e.target.value) })} className="w-full accent-[#d4af37]" />
                <p className="text-xs text-muted">Usado pelas estratégias Diversificação e Híbrida (limite de sobreposição entre jogos).</p>
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Simulações Monte Carlo">
                  <select className="input" value={form.simulations} onChange={(e) => setForm({ ...form, simulations: parseInt(e.target.value, 10) })}>
                    {[10000, 100000, 500000, 1000000].map((s) => <option key={s} value={s}>{fmtInt(s)}</option>)}
                  </select>
                </Field>
                <Field label="Semente (opcional)"><input className="input num" value={form.seed} onChange={(e) => setForm({ ...form, seed: e.target.value.replace(/\D/g, "") })} placeholder="aleatória" /></Field>
              </div>
              <div className="rounded-lg bg-ink border border-line p-3 text-sm flex justify-between">
                <span className="text-muted">{plannedGames} jogo(s) × {fmtBRL(cost)}</span>
                <b className="num text-gold">{fmtBRL(plannedGames * cost)}</b>
              </div>
              <p className="text-[11px] text-muted">{current.price_reference}</p>
              <button className="btn btn-gold w-full justify-center" disabled={busy || !form.k}>{busy ? "Gerando e simulando…" : "Gerar combinações"}</button>
            </form>
          )}
        </Card>

        <div className="space-y-4 min-w-0">
          {err && <ErrorBox message={err} />}
          {!res && !err && <div className="card p-8 text-center text-muted text-sm">Configure os parâmetros e gere sua carteira. Os resultados incluem justificativa matemática, probabilidades exatas e uma simulação de Monte Carlo da carteira inteira.</div>}
          {res && (
            <>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                <Stat label="Jogos" value={res.plan.n_games} hint={`${res.numbers_per_game} dezenas cada`} />
                <Stat label="Custo total" value={fmtBRL(res.plan.total_cost)} hint={res.plan.leftover != null ? `Sobra ${fmtBRL(res.plan.leftover)}` : undefined} accent />
                <Stat label="P(≥1 prêmio) simulada" value={fmtPct(res.simulation.p_at_least_one_prize, 2)} hint={`± ${fmtPct(res.simulation.std_error * 1.96, 2)} (95%) · ${fmtInt(res.simulation.simulations)} sorteios`} />
                <Stat label="Sobreposição máx." value={`${res.portfolio.max_overlap}`} hint={`média ${fmtNum(res.portfolio.mean_overlap)} · aleatória ≈ ${fmtNum(res.portfolio.expected_overlap_random)}`} />
              </div>

              <Card title="Justificativa matemática" right={<button className="btn btn-ghost !py-1.5 text-xs" onClick={() => downloadPdf(res.lottery, res.games.map((g: any) => ({ numbers: g.numbers, extras: g.extras, cost: g.cost })), { strategy: res.strategy, seed: res.seed, title: `${res.strategy_info.name} — ${res.games.length} jogos` }).catch((e) => setErr(e.message))}>Exportar PDF</button>}>
                <ul className="space-y-1.5 text-sm list-disc pl-5">{res.justification.map((j: string, i: number) => <li key={i}>{j}</li>)}</ul>
                {res.notes.length > 0 && <div className="mt-3 space-y-1">{res.notes.map((n: string, i: number) => <Note key={i}>{n}</Note>)}</div>}
                <p className="text-xs text-muted mt-3">Semente: <span className="num">{res.seed}</span> (reprodutível) · histórico até o concurso {res.history_until_contest ?? "—"} · execução #{res.generation_run_id}</p>
              </Card>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <Card title="Probabilidade exata por jogo" subtitle={`Aposta de ${res.numbers_per_game} dezenas = ${res.probabilities_per_game.simple_bets} aposta(s) simples`}>
                  <table className="data"><thead><tr><th>Faixa</th><th className="text-right">Probabilidade</th><th className="text-right">1 em</th></tr></thead>
                    <tbody>{res.probabilities_per_game.tiers.map((t: any) => <tr key={t.label}><td>{t.label}</td><td className="num text-right">{t.probability < 0.0001 ? t.probability.toExponential(3) : fmtPct(t.probability, 3)}</td><td className="num text-right text-gold">{!t.odds_1_in ? "—" : t.odds_1_in >= 100 ? fmtInt(Math.round(t.odds_1_in)) : fmtNum(t.odds_1_in, 2)}</td></tr>)}</tbody>
                  </table>
                  <p className="text-xs text-muted mt-2">{res.probabilities_per_game.p_any_prize_note}: {fmtPct(res.probabilities_per_game.p_any_prize, 2)}</p>
                </Card>
                <Card title="Métricas da carteira">
                  <table className="data"><tbody>
                    <tr><td>Dezenas distintas cobertas</td><td className="num text-right">{res.portfolio.distinct_numbers}/{res.portfolio.universe}</td></tr>
                    <tr><td>Pares de dezenas cobertos</td><td className="num text-right">{fmtInt(res.portfolio.pairs_covered)} ({fmtPct(res.portfolio.pair_coverage)})</td></tr>
                    <tr><td>Índice de diversidade</td><td className="num text-right">{fmtNum(res.portfolio.diversity_score, 3)}</td></tr>
                    <tr><td>Equilíbrio de uso (CV, menor = melhor)</td><td className="num text-right">{fmtNum(res.portfolio.usage_cv, 3)}</td></tr>
                    <tr><td>Jogos premiados esperados/concurso</td><td className="num text-right">{fmtNum(res.simulation.expected_prized_games, 3)}</td></tr>
                    <tr><td>Pares de jogos redundantes</td><td className="num text-right">{res.portfolio.redundant_pairs.length}</td></tr>
                  </tbody></table>
                  <p className="text-[11px] text-muted mt-2">Simulação: {res.simulation.data_kind}.</p>
                </Card>
              </div>

              <Card title={`Jogos (${res.games.length})`} subtitle={`Estratégia: ${res.strategy_info.name}`}>
                <ul className="divide-y divide-line/60">
                  {res.games.map((g: any, i: number) => (
                    <li key={i} className="py-3 flex flex-col gap-2">
                      <div className="flex items-start gap-3">
                        <div className="num text-xs text-muted w-8 pt-2 shrink-0">#{i + 1}</div>
                        <div className="flex-1 min-w-0"><Balls numbers={g.numbers} />
                          {g.extras && <div className="text-xs text-muted mt-1">{current?.extra?.name}: <span className="text-gold num">{g.extras.join(", ")}</span></div>}
                        </div>
                        <button className="btn btn-ghost !py-1.5 text-xs shrink-0" onClick={() => save(i, g)} disabled={saved[i] === "ok"}>
                          {saved[i] === "ok" ? "★ Salvo" : "☆ Favoritar"}
                        </button>
                      </div>
                      <div className="text-xs text-muted flex flex-wrap gap-x-5 gap-y-1 pl-11">
                        <span>P/I <b className="text-text num">{g.evens}/{g.odds}</b></span>
                        <span>Soma <b className="text-text num">{g.sum}</b></span>
                        <span title="Distribuição por faixas">Faixas <b className="text-text num">{g.ranges.map((r: any) => r.count).join("-")}</b></span>
                        <span>Custo <b className="text-text num">{fmtBRL(g.cost)}</b></span>
                        {g.history && <span title={g.history.note}>Histórico: máx. {g.history.max_hits_in_history} acertos; atingiria faixa em {fmtInt(g.history.past_draws_with_prize_level_hits)} de {fmtInt(g.history.n_draws)} sorteios</span>}
                      </div>
                      {saved[i] && saved[i] !== "ok" && <span className="text-xs text-bad pl-11">{saved[i] === "login" ? <Link href="/favoritos" className="underline">Entre para salvar</Link> : saved[i]}</span>}
                    </li>
                  ))}
                </ul>
              </Card>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="block"><span className="label block mb-1.5">{label}</span>{children}</label>;
}
