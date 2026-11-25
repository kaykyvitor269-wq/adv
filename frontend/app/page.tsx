"use client";
import Link from "next/link";
import { PageHeader } from "@/components/Shell";
import { CompareChart, FrequencyChart, Histogram } from "@/components/charts";
import { Balls, Card, ErrorBox, Loading, LotteryPicker, NoData, Note, Stat } from "@/components/ui";
import { fmtBRL, fmtDate, fmtDateTime, fmtInt, fmtNum, fmtPct, pad, useApi } from "@/lib/api";
import { useLottery } from "@/lib/lottery";

export default function Dashboard() {
  const { slug, current, error: lerr, reload: lreload } = useLottery();
  const has = (current?.stored_contests || 0) > 0;
  const ov = useApi(has ? `/lotteries/${slug}/stats/overview` : null, [slug, has]);
  const contests = useApi(has ? `/lotteries/${slug}/contests?limit=6` : null, [slug, has]);
  const report = useApi(has ? `/intelligence/report/${slug}` : null, [slug, has]);
  const bts = useApi(`/backtests?lottery=${slug}&limit=5`, [slug]);
  const gens = useApi(`/generations?lottery=${slug}&limit=4`, [slug]);
  const o = ov.data;

  return (
    <div>
      <PageHeader title="Painel de Inteligência" subtitle="Visão consolidada da modalidade com base exclusivamente nos resultados oficiais armazenados." />
      {lerr && <div className="mb-4"><ErrorBox message={lerr} onRetry={lreload} /></div>}
      <div className="mb-5"><LotteryPicker /></div>

      {current && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-5">
          <Stat label="Concursos na base" value={fmtInt(current.stored_contests)} hint={current.last_sync?.latest_official ? `Oficial mais recente: ${current.last_sync.latest_official}` : undefined} accent />
          <Stat label="Último concurso" value={current.last_contest ?? "—"} hint={fmtDate(current.last_draw_date)} />
          <Stat label="Última atualização" value={<span className="text-base">{fmtDateTime(current.last_sync?.finished_at || current.last_sync?.started_at)}</span>}
            hint={current.last_sync ? `Status: ${current.last_sync.status}` : "Nenhuma coleta ainda"} />
          <Stat label="Combinações possíveis" value={fmtInt(current.total_combinations)} hint={`Aposta mínima ${fmtBRL(current.price)}`} />
        </div>
      )}

      {current && !has && <NoData name={current.name} />}

      {has && (
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-4 items-start">
          <Card className="xl:col-span-2" title="Frequência histórica das dezenas" subtitle={o ? `${fmtInt(o.frequency.n_draws)} sorteios · linha azul = valor esperado num sorteio uniforme` : undefined}>
            {ov.error ? <ErrorBox message={ov.error} /> : !o ? <Loading rows={6} /> : (
              <>
                <FrequencyChart items={o.frequency.items} expected={o.frequency.expected_per_number} />
                <div className="mt-3"><Note>{o.frequency.interpretation}</Note></div>
              </>
            )}
          </Card>

          <Card title="Últimos concursos" right={<Link className="text-xs text-gold" href="/estatisticas">ver análises →</Link>}>
            {contests.error ? <ErrorBox message={contests.error} /> : !contests.data ? <Loading rows={6} /> : (
              <ul className="space-y-3">
                {contests.data.items.map((c: any) => (
                  <li key={c.number} className="border-b border-line/60 pb-3 last:border-0">
                    <div className="flex justify-between text-xs text-muted mb-1.5">
                      <span>Concurso <b className="text-text num">{c.number}</b> · {fmtDate(c.date)}</span>
                      <span className={c.accumulated ? "text-gold" : ""}>{c.accumulated ? "Acumulou" : "Saiu"}</span>
                    </div>
                    <Balls numbers={c.numbers} gold />
                    {c.numbers_second && <div className="mt-1.5"><Balls numbers={c.numbers_second} /></div>}
                    {c.extras && <div className="text-xs text-muted mt-1">{current?.extra?.name}: <span className="text-text">{c.extras.join(", ")}</span></div>}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title="Mais e menos frequentes" subtitle="Histórico completo · descritivo, não preditivo">
            {!o ? <Loading /> : (
              <div className="grid grid-cols-2 gap-4">
                {(["most", "least"] as const).map((k) => (
                  <div key={k}>
                    <div className="label mb-2">{k === "most" ? "Mais sorteadas" : "Menos sorteadas"}</div>
                    <table className="data"><tbody>
                      {o.frequency[k].slice(0, 8).map((x: any) => (
                        <tr key={x.number}><td><span className="num font-semibold">{pad(x.number)}</span></td>
                          <td className="num text-right">{fmtInt(x.count)}</td>
                          <td className={`num text-right text-xs ${x.deviation >= 0 ? "text-good" : "text-bad"}`}>{x.deviation >= 0 ? "+" : ""}{fmtPct(x.deviation)}</td></tr>
                      ))}
                    </tbody></table>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card title="Pares × ímpares" subtitle="Observado vs. distribuição hipergeométrica teórica">
            {!o ? <Loading /> : <CompareChart items={o.parity.distribution} xKey="label" />}
          </Card>

          <Card title="Soma das dezenas" subtitle={o ? `Média ${fmtNum(o.sums.mean, 1)} · teórica ${fmtNum(o.sums.expected_mean, 1)}` : undefined}>
            {!o ? <Loading /> : <Histogram items={o.sums.histogram} refX={o.sums.expected_mean} />}
          </Card>

          <Card className="xl:col-span-2" title="Relatório do LotoMind Intelligence" subtitle={report.data ? `Gerado com dados até o concurso ${report.data.data_until_contest}` : undefined}
            right={<Link href="/inteligencia" className="text-xs text-gold">perguntar →</Link>}>
            {report.error ? <ErrorBox message={report.error} /> : !report.data ? <Loading rows={5} /> : (
              <div className="grid md:grid-cols-2 gap-x-6 gap-y-3">
                {report.data.sections.map((s: any) => (
                  <div key={s.title}><div className="label mb-0.5">{s.title}</div><p className="text-sm leading-relaxed">{s.body}</p></div>
                ))}
              </div>
            )}
          </Card>

          <Card title="Indicadores do último concurso">
            {!o ? <Loading /> : (
              <div className="space-y-3 text-sm">
                <Row k="Dezenas repetidas do anterior" v={o.repetition.last ?? "—"} h={`média ${fmtNum(o.repetition.mean)} · teórica ${fmtNum(o.repetition.expected_mean)}`} />
                <Row k="Sorteios com consecutivas" v={fmtPct(o.consecutive.share_with_consecutive)} h={`teórico ${fmtPct(o.consecutive.expected_share_with_consecutive)}`} />
                <Row k="Maior atraso atual" v={`${pad(o.delays.items[0].number)} · ${o.delays.items[0].current_delay}`} h={`intervalo médio esperado ${fmtNum(o.delays.expected_gap, 1)}`} />
                <Row k="Persistência preditiva (ρ)" v={fmtNum(o.persistence.mean_spearman, 3)} h={o.persistence.p_value != null ? `p = ${fmtNum(o.persistence.p_value, 3)}` : ""} />
              </div>
            )}
          </Card>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 mt-4">
        <Card title="Histórico de desempenho (backtesting)" right={<Link href="/backtest" className="text-xs text-gold">executar →</Link>}>
          {bts.error ? <ErrorBox message={bts.error} /> : !bts.data ? <Loading /> : bts.data.length === 0 ?
            <p className="text-sm text-muted">Nenhum backtesting executado para esta modalidade.</p> : (
              <ul className="space-y-2 text-sm">
                {bts.data.map((b: any) => (
                  <li key={b.id} className="border-b border-line/60 pb-2 last:border-0">
                    <div className="flex justify-between text-xs text-muted"><span>#{b.id} · concursos {b.test_range?.from}–{b.test_range?.to}</span><span>{fmtDateTime(b.created_at)}</span></div>
                    <Link href={`/backtest?id=${b.id}`} className="hover:text-gold">{b.conclusion}</Link>
                  </li>
                ))}
              </ul>
            )}
        </Card>
        <Card title="Jogos gerados recentemente" right={<Link href="/gerador" className="text-xs text-gold">gerar →</Link>}>
          {gens.error ? <ErrorBox message={gens.error} /> : !gens.data ? <Loading /> : gens.data.length === 0 ?
            <p className="text-sm text-muted">Nenhum jogo gerado ainda para esta modalidade.</p> : (
              <ul className="space-y-3">
                {gens.data.map((g: any) => (
                  <li key={g.id}>
                    <div className="text-xs text-muted mb-1">#{g.id} · {g.strategy} · {g.n_games} jogos · {fmtDateTime(g.created_at)}</div>
                    <Balls numbers={g.games[0].numbers} />
                  </li>
                ))}
              </ul>
            )}
        </Card>
      </div>
    </div>
  );
}

function Row({ k, v, h }: { k: string; v: React.ReactNode; h?: string }) {
  return (
    <div className="flex items-center justify-between gap-3 border-b border-line/60 pb-2 last:border-0">
      <div><div>{k}</div>{h && <div className="text-xs text-muted">{h}</div>}</div>
      <div className="num text-lg font-semibold text-gold">{v}</div>
    </div>
  );
}
