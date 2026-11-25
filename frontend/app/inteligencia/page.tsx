"use client";
import { useEffect, useRef, useState } from "react";
import { PageHeader } from "@/components/Shell";
import { CompareChart, FrequencyChart, Histogram } from "@/components/charts";
import { Card, ErrorBox, LotteryPicker } from "@/components/ui";
import { api, fmtDateTime, useApi } from "@/lib/api";
import { useLottery } from "@/lib/lottery";

const SUGGESTIONS = [
  "Quais dezenas tiveram maior frequência nos últimos 100 concursos?",
  "Qual foi a distribuição de pares e ímpares?",
  "Quais estratégias tiveram melhor desempenho no backtesting?",
  "Como distribuir 20 jogos para maximizar a diversidade?",
  "Qual a probabilidade matemática de acertar 11, 12, 13, 14 ou 15 pontos?",
  "Qual o custo e a cobertura de 10 jogos com 16 dezenas?",
  "Quais dezenas estão mais atrasadas?",
  "Quais os trios mais frequentes?",
  "Qual o último resultado?",
  "É possível prever o próximo concurso?",
];

type Msg = { role: "user" | "agent"; text: string; resp?: any; error?: boolean };

export default function Intelligence() {
  const { slug, current } = useLottery();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const logs = useApi("/intelligence/logs?limit=12", [msgs.length]);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [msgs]);

  const ask = async (question: string) => {
    if (!question.trim() || busy) return;
    setMsgs((m) => [...m, { role: "user", text: question }]); setQ(""); setBusy(true);
    try {
      const r = await api("/intelligence/ask", { method: "POST", json: { question, lottery: slug } });
      setMsgs((m) => [...m, { role: "agent", text: r.answer, resp: r }]);
    } catch (e: any) { setMsgs((m) => [...m, { role: "agent", text: e.message, error: true }]); } finally { setBusy(false); }
  };

  return (
    <div>
      <PageHeader title="Central de Inteligência" subtitle="LotoMind Intelligence responde com consultas ao banco oficial, cálculos exatos e testes estatísticos. Motor determinístico: nenhuma resposta é gerada por IA generativa e nenhuma previsão é inventada." />
      <div className="mb-4"><LotteryPicker /></div>
      <div className="grid grid-cols-1 xl:grid-cols-[1fr_320px] gap-4 items-start">
        <div className="card flex flex-col h-[calc(100vh-240px)] min-h-[480px] min-w-0">
          <div className="flex-1 overflow-y-auto p-4 space-y-4" aria-live="polite">
            {msgs.length === 0 && (
              <div className="text-center py-8">
                <div className="text-gold text-3xl mb-2">◉</div>
                <p className="text-sm text-muted mb-4">Pergunte sobre a {current?.name || "modalidade"} (ou cite outra no texto). Sugestões:</p>
                <div className="flex flex-wrap justify-center gap-2 max-w-3xl mx-auto">
                  {SUGGESTIONS.map((s) => <button key={s} onClick={() => ask(s)} className="text-xs px-3 py-1.5 rounded-full border border-line hover:border-gold hover:text-gold transition text-left">{s}</button>)}
                </div>
              </div>
            )}
            {msgs.map((m, i) => m.role === "user" ? (
              <div key={i} className="flex justify-end fade-in"><div className="max-w-[85%] rounded-2xl rounded-br-sm bg-blue/15 border border-blue/30 px-4 py-2 text-sm">{m.text}</div></div>
            ) : (
              <div key={i} className="fade-in max-w-[95%]">
                <div className={`rounded-2xl rounded-bl-sm border px-4 py-3 text-sm whitespace-pre-line leading-relaxed ${m.error ? "border-bad/40 bg-bad/10" : "border-line bg-panel2"}`}>
                  {m.resp && <div className="label mb-1.5 text-gold">{m.resp.lottery_name} · {m.resp.intent}</div>}
                  {m.text}
                  {m.resp?.chart && <div className="mt-3"><AnswerChart chart={m.resp.chart} /></div>}
                </div>
                {m.resp && (
                  <div className="text-[11px] text-muted mt-1.5 pl-1 space-x-2">
                    <span>Fonte: {m.resp.provenance.source}</span>
                    {m.resp.provenance.contests_used && <span>· concursos {m.resp.provenance.contests_used.from}–{m.resp.provenance.contests_used.to} ({m.resp.provenance.contests_used.n})</span>}
                    {m.resp.provenance.last_sync_at && <span>· coleta {fmtDateTime(m.resp.provenance.last_sync_at)}</span>}
                  </div>
                )}
              </div>
            ))}
            {busy && <div className="text-sm text-muted animate-pulse">Calculando com os dados oficiais…</div>}
            <div ref={end} />
          </div>
          <form className="border-t border-line p-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
            <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ex.: Quais dezenas mais saíram nos últimos 50 concursos da Mega-Sena?" maxLength={500} aria-label="Pergunta" />
            <button className="btn btn-gold" disabled={busy || !q.trim()}>Perguntar</button>
          </form>
        </div>
        <div className="space-y-4">
          <Card title="Como o agente funciona">
            <ul className="text-xs text-muted space-y-1.5 list-disc pl-4">
              <li>Interpreta a pergunta e escolhe uma ferramenta de cálculo (frequência, paridade, probabilidade exata, backtesting, simulação…).</li>
              <li>Lê apenas dados oficiais — não pode alterar resultados históricos.</li>
              <li>Cada resposta informa os concursos usados e a hora da última coleta.</li>
              <li>Toda consulta fica registrada para auditoria.</li>
            </ul>
          </Card>
          <Card title="Registro de análises">
            {logs.error ? <ErrorBox message={logs.error} /> : (
              <ul className="space-y-2 text-xs">{(logs.data || []).map((l: any) => (
                <li key={l.id} className="border-b border-line/60 pb-2 last:border-0"><div className="text-muted">{fmtDateTime(l.created_at)} · {l.lottery} · {l.intent}</div><div className="truncate" title={l.input}>{l.input}</div></li>
              ))}</ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

function AnswerChart({ chart }: { chart: any }) {
  if (chart.type === "bar") return <FrequencyChart items={chart.items} expected={chart.reference} height={200} />;
  if (chart.type === "bar_compare") return <CompareChart items={chart.items} xKey={chart.x} height={200} />;
  if (chart.type === "histogram") return <Histogram items={chart.items} height={200} />;
  return null;
}
