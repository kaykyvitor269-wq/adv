"use client";
import { useState } from "react";
import { PageHeader } from "@/components/Shell";
import { CompareChart, FrequencyChart, Histogram, SimpleBars } from "@/components/charts";
import { Balls, Card, ErrorBox, Loading, LotteryPicker, NoData, Note, Segmented } from "@/components/ui";
import { api, fmtInt, fmtNum, fmtPct, pad, useApi } from "@/lib/api";
import { useLottery } from "@/lib/lottery";

const WINDOWS = [{ value: 0, label: "Tudo" }, { value: 10, label: "10" }, { value: 20, label: "20" }, { value: 50, label: "50" },
  { value: 100, label: "100" }, { value: 200, label: "200" }, { value: -1, label: "Período" }];

export default function Stats() {
  const { slug, current } = useLottery();
  const [win, setWin] = useState(100);
  const [range, setRange] = useState({ start: "", end: "" });
  const [applied, setApplied] = useState({ start: "", end: "" });
  const [comboSize, setComboSize] = useState(2);
  const has = (current?.stored_contests || 0) > 0;
  const q = win === -1 ? `start=${applied.start || 1}&end=${applied.end || current?.last_contest || 1}` : win ? `window=${win}` : "";
  const ready = has && (win !== -1 || applied.start !== "");
  const k = [slug, q, ready];
  const freq = useApi(ready ? `/lotteries/${slug}/stats/frequency?${q}` : null, k);
  const parity = useApi(ready ? `/lotteries/${slug}/stats/parity?${q}` : null, k);
  const ranges = useApi(ready ? `/lotteries/${slug}/stats/ranges?${q}` : null, k);
  const sums = useApi(ready ? `/lotteries/${slug}/stats/sums?${q}` : null, k);
  const rep = useApi(ready ? `/lotteries/${slug}/stats/repetition?${q}` : null, k);
  const cons = useApi(ready ? `/lotteries/${slug}/stats/consecutive?${q}` : null, k);
  const spatial = useApi(ready ? `/lotteries/${slug}/stats/spatial?${q}` : null, k);
  const delays = useApi(has ? `/lotteries/${slug}/stats/delays` : null, [slug, has]);
  const persist = useApi(has ? `/lotteries/${slug}/stats/persistence?window=${(current?.stored_contests || 0) >= 400 ? 100 : 20}` : null, [slug, has]);
  const combos = useApi(ready ? `/lotteries/${slug}/stats/combinations?size=${comboSize}&top=15${win > 0 ? `&window=${win}` : ""}` : null, [...k, comboSize]);

  return (
    <div>
      <PageHeader title="Motor Estatístico" subtitle="Toda métrica é comparada ao valor teórico de um sorteio justo. Diferenças compatíveis com o acaso são sinalizadas — frequência passada não é capacidade preditiva." />
      <div className="mb-4"><LotteryPicker /></div>
      {current && !has ? <NoData name={current.name} /> : (
        <>
          <div className="card p-3 mb-4 flex flex-wrap items-center gap-3">
            <span className="label">Janela (concursos)</span>
            <Segmented value={win} options={WINDOWS} onChange={setWin} />
            {win === -1 && (
              <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); setApplied(range); }}>
                <input className="input !w-24" type="number" min={1} placeholder="de" value={range.start} onChange={(e) => setRange({ ...range, start: e.target.value })} aria-label="Concurso inicial" />
                <input className="input !w-24" type="number" min={1} placeholder="até" value={range.end} onChange={(e) => setRange({ ...range, end: e.target.value })} aria-label="Concurso final" />
                <button className="btn btn-ghost !py-1.5" disabled={!range.start}>Aplicar</button>
              </form>
            )}
            {freq.data && <span className="text-xs text-muted">{fmtInt(freq.data.n_contests)} concursos ({freq.data.first_contest}–{freq.data.last_contest})</span>}
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
            <Card className="xl:col-span-2" title="Frequência por dezena" subtitle={freq.data ? `χ² = ${fmtNum(freq.data.chi2, 1)} (gl ${freq.data.chi2_df}) · p = ${fmtNum(freq.data.p_value, 4)}` : undefined}>
              {freq.error ? <ErrorBox message={freq.error} /> : !freq.data ? <Loading rows={6} /> : <>
                <FrequencyChart items={freq.data.items} expected={freq.data.expected_per_number} />
                <div className="mt-3"><Note>{freq.data.interpretation}</Note></div>
              </>}
            </Card>

            <Card title="Teste de capacidade preditiva" subtitle="A frequência de uma janela prevê a seguinte? (Spearman entre blocos)">
              {persist.error ? <ErrorBox message={persist.error} /> : !persist.data ? <Loading /> : <>
                <div className="grid grid-cols-3 gap-2 mb-3 text-center">
                  <div><div className="label">ρ médio</div><div className="num text-xl text-gold">{fmtNum(persist.data.mean_spearman, 3)}</div></div>
                  <div><div className="label">p-valor</div><div className="num text-xl">{fmtNum(persist.data.p_value, 3)}</div></div>
                  <div><div className="label">pares</div><div className="num text-xl">{persist.data.n_pairs}</div></div>
                </div>
                <Note>{persist.data.interpretation}</Note>
              </>}
            </Card>

            <Card title="Pares × ímpares" subtitle={parity.data?.p_value != null ? `Aderência à teoria: p = ${fmtNum(parity.data.p_value, 3)}` : undefined}>
              {!parity.data ? <Loading /> : <CompareChart items={parity.data.distribution} xKey="label" />}
            </Card>

            <Card title="Distribuição por faixas" subtitle="Média de dezenas por sorteio em cada faixa">
              {!ranges.data ? <Loading /> : <>
                <table className="data"><thead><tr><th>Faixa</th><th className="text-right">Média</th><th className="text-right">Teórica</th></tr></thead><tbody>
                  {ranges.data.ranges.map((r: any) => <tr key={r.range}><td className="num">{r.range}</td><td className="num text-right">{fmtNum(r.mean)}</td><td className="num text-right text-muted">{fmtNum(r.expected_mean)}</td></tr>)}
                </tbody></table>
                <div className="label mt-3 mb-1">Padrões mais comuns</div>
                <div className="flex flex-wrap gap-1.5">{Object.entries(ranges.data.top_patterns).slice(0, 6).map(([p, c]: any) =>
                  <span key={p} className="num text-xs px-2 py-1 rounded bg-panel2 border border-line">{p} <span className="text-muted">×{c}</span></span>)}</div>
              </>}
            </Card>

            <Card title="Soma total" subtitle={sums.data ? `Média ${fmtNum(sums.data.mean, 1)} (teórica ${fmtNum(sums.data.expected_mean, 1)}) · desvio ${fmtNum(sums.data.std, 1)} (teórico ${fmtNum(sums.data.expected_std, 1)})` : undefined}>
              {!sums.data ? <Loading /> : <Histogram items={sums.data.histogram} refX={sums.data.expected_mean} />}
            </Card>

            <Card title="Repetição entre concursos consecutivos" subtitle={rep.data ? `Média ${fmtNum(rep.data.mean)} · teórica ${fmtNum(rep.data.expected_mean)}${rep.data.p_value != null ? ` · p = ${fmtNum(rep.data.p_value, 3)}` : ""}` : undefined}>
              {!rep.data ? <Loading /> : <CompareChart items={rep.data.distribution.filter((d: any) => d.expected_pct > 0.001 || d.observed)} xKey="value" />}
            </Card>

            <Card title="Sequências consecutivas" subtitle={cons.data?.share_with_consecutive != null ? `${fmtPct(cons.data.share_with_consecutive)} dos sorteios com ≥1 par consecutivo (teórico ${fmtPct(cons.data.expected_share_with_consecutive)})` : undefined}>
              {!cons.data ? <Loading /> : <SimpleBars items={cons.data.longest_run_distribution} xKey="length" yKey="pct" name="Maior sequência" format={(v) => `${Math.round(v * 100)}%`} />}
            </Card>

            <Card title="Distribuição espacial no volante" subtitle="Intensidade = aparições da dezena">
              {!spatial.data ? <Loading /> : <Heatmap grid={spatial.data.grid} />}
            </Card>

            <Card className="xl:col-span-2" title="Dezenas atrasadas" subtitle={delays.data?.note}>
              {!delays.data ? <Loading /> : (
                <div className="overflow-x-auto"><table className="data"><thead><tr><th>Dezena</th><th className="text-right">Atraso atual</th><th className="text-right">Intervalo médio</th><th className="text-right">Maior intervalo</th><th className="text-right">Aparições</th><th className="text-right">P(atraso ≥ atual)</th></tr></thead>
                  <tbody>{delays.data.items.slice(0, 12).map((d: any) => <tr key={d.number}>
                    <td className="num font-semibold">{pad(d.number)}</td><td className="num text-right text-gold">{d.current_delay}</td>
                    <td className="num text-right">{fmtNum(d.mean_gap, 1)}</td><td className="num text-right">{d.max_gap ?? "—"}</td>
                    <td className="num text-right">{fmtInt(d.appearances)}</td><td className="num text-right text-muted">{fmtPct(d.p_delay_at_least, 2)}</td></tr>)}</tbody>
                </table></div>
              )}
            </Card>

            <Card title="Combinações mais frequentes" right={<Segmented value={comboSize} options={[{ value: 2, label: "Pares" }, { value: 3, label: "Trios" }]} onChange={setComboSize} />}
              subtitle={combos.data ? `Esperado por combinação: ${fmtNum(combos.data.expected_per_combination, 1)}` : undefined}>
              {!combos.data ? <Loading rows={6} /> : <>
                <table className="data"><tbody>{combos.data.items.map((c: any, i: number) =>
                  <tr key={i}><td className="num">{c.numbers.map(pad).join(" · ")}</td><td className="num text-right text-gold">{c.count}</td></tr>)}</tbody></table>
                <div className="mt-2"><Note>{combos.data.note}</Note></div>
              </>}
            </Card>

            <IntersectionTool slug={slug} last={current?.last_contest || 1} />
          </div>
        </>
      )}
    </div>
  );
}

function Heatmap({ grid }: { grid: { number: number; count: number }[][] }) {
  const all = grid.flat().map((c) => c.count);
  const min = Math.min(...all), max = Math.max(...all);
  return (
    <div className="space-y-1">
      {grid.map((row, i) => (
        <div key={i} className="flex gap-1">
          {row.map((c) => {
            const t = max === min ? 0.5 : (c.count - min) / (max - min);
            return <div key={c.number} title={`Dezena ${pad(c.number)}: ${c.count}`}
              className="flex-1 aspect-square min-w-0 rounded grid place-items-center num text-[10px]"
              style={{ background: `rgba(179,141,36,${0.12 + t * 0.78})`, color: t > 0.55 ? "#141108" : "#e8e9ee" }}>{pad(c.number)}</div>;
          })}
        </div>
      ))}
      <div className="flex justify-between text-[10px] text-muted pt-1"><span>menos ({min})</span><span>mais ({max})</span></div>
    </div>
  );
}

function IntersectionTool({ slug, last }: { slug: string; last: number }) {
  const [a, setA] = useState(String(Math.max(1, last - 1)));
  const [b, setB] = useState(String(last));
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => { setErr(null); try { setRes(await api(`/lotteries/${slug}/stats/intersection?a=${a}&b=${b}`)); } catch (e: any) { setErr(e.message); } };
  return (
    <Card title="Interseção entre concursos">
      <div className="flex gap-2 mb-3">
        <input className="input" type="number" value={a} onChange={(e) => setA(e.target.value)} aria-label="Concurso A" />
        <input className="input" type="number" value={b} onChange={(e) => setB(e.target.value)} aria-label="Concurso B" />
        <button className="btn btn-gold" onClick={run}>Comparar</button>
      </div>
      {err && <ErrorBox message={err} />}
      {res && <div className="space-y-2 text-sm fade-in">
        <div className="text-xs text-muted">Concurso {res.a}</div><Balls numbers={res.numbers_a} highlight={res.common} />
        <div className="text-xs text-muted">Concurso {res.b}</div><Balls numbers={res.numbers_b} highlight={res.common} />
        <p><b className="text-gold num">{res.n_common}</b> em comum · esperado ao acaso: <span className="num">{fmtNum(res.expected_common)}</span></p>
      </div>}
    </Card>
  );
}
