"use client";
import { PageHeader } from "@/components/Shell";
import { Card, ErrorBox, Loading } from "@/components/ui";
import { fmtDate, fmtDateTime, fmtInt, useApi } from "@/lib/api";
import { useLottery } from "@/lib/lottery";

const BADGE: Record<string, string> = { ok: "text-good border-good/40", partial: "text-gold border-gold/40", failed: "text-bad border-bad/40", running: "text-blue border-blue/40" };

export default function Data() {
  const { lotteries, loading, error } = useLottery();
  const runs = useApi("/sync/status?limit=40");
  const errs = useApi("/sync/errors?limit=50");
  return (
    <div>
      <PageHeader title="Dados & Coleta" subtitle="Rastreabilidade da importação dos resultados oficiais: origem, horário, contagens e falhas. Dados oficiais e dados simulados ficam em tabelas separadas." />
      {error && <ErrorBox message={error} />}
      <Card title="Cobertura da base oficial" subtitle="Fonte: API pública do Portal Loterias Caixa (servicebus2.caixa.gov.br)">
        {loading ? <Loading /> : (
          <div className="overflow-x-auto"><table className="data min-w-[720px]">
            <thead><tr><th>Modalidade</th><th className="text-right">Armazenados</th><th className="text-right">Último oficial</th><th className="text-right">Pendentes</th><th>Último sorteio</th><th>Última coleta</th><th>Status</th></tr></thead>
            <tbody>{lotteries.map((l) => {
              const off = l.last_sync?.latest_official;
              const pend = off != null ? Math.max(0, off - l.stored_contests) : null;
              return <tr key={l.slug}><td><span className="inline-block w-2 h-2 rounded-full mr-2" style={{ background: l.color }} />{l.name}</td>
                <td className="num text-right">{fmtInt(l.stored_contests)}</td><td className="num text-right">{off ?? "—"}</td>
                <td className={`num text-right ${pend ? "text-gold" : "text-muted"}`}>{pend ?? "—"}</td>
                <td>{fmtDate(l.last_draw_date)}</td><td>{fmtDateTime(l.last_sync?.finished_at || l.last_sync?.started_at)}</td>
                <td>{l.last_sync ? <span className={`text-xs px-2 py-0.5 rounded-full border ${BADGE[l.last_sync.status] || ""}`}>{l.last_sync.status}</span> : "—"}</td></tr>;
            })}</tbody></table></div>
        )}
      </Card>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 mt-4">
        <Card title="Execuções de sincronização">
          {runs.error ? <ErrorBox message={runs.error} /> : !runs.data ? <Loading rows={6} /> : (
            <ul className="space-y-2 text-sm max-h-[520px] overflow-y-auto">{runs.data.map((r: any) => (
              <li key={r.id} className="border-b border-line/60 pb-2 last:border-0">
                <div className="flex justify-between gap-2 text-xs text-muted"><span>#{r.id} · {r.lottery} · {fmtDateTime(r.started_at)}</span>
                  <span className={`px-2 rounded-full border ${BADGE[r.status] || ""}`}>{r.status}</span></div>
                <div className="text-xs mt-0.5">{r.message || "em andamento…"}</div>
                <div className="text-[11px] text-muted truncate">{r.source}</div>
              </li>))}</ul>
          )}
        </Card>
        <Card title="Erros de coleta" subtitle="Falhas são registradas e os concursos ausentes são reprocessados na próxima execução.">
          {errs.error ? <ErrorBox message={errs.error} /> : !errs.data ? <Loading /> : errs.data.length === 0 ? <p className="text-sm text-good">Nenhum erro de coleta registrado.</p> : (
            <ul className="space-y-2 text-xs max-h-[520px] overflow-y-auto">{errs.data.map((e: any) => (
              <li key={e.id} className="border-b border-line/60 pb-2"><div className="text-muted">{fmtDateTime(e.occurred_at)} · {e.lottery} · concurso {e.contest ?? "—"} · <b className="text-bad">{e.kind}</b></div><div>{e.detail}</div></li>))}</ul>
          )}
        </Card>
      </div>
    </div>
  );
}
