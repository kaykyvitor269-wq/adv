"""LotoMind Intelligence — agente analítico determinístico.

Não usa IA generativa: cada pergunta é roteada para uma ferramenta de cálculo (consulta ao
banco oficial, estatística, probabilidade exata, backtesting). Toda resposta traz a
proveniência (concursos usados, fonte oficial, horário da última coleta) e fica registrada
em analysis_logs. O agente tem acesso SOMENTE DE LEITURA aos dados oficiais.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..analytics import stats
from ..analytics.data import DrawSet, load_drawset
from ..analytics.probability import tier_probabilities
from ..backtest.engine import BacktestRequest, run_backtest
from ..generator.service import GenerateRequest, generate
from ..lotteries.rules import LOTTERIES, LotteryRules, get_rules
from ..models import AnalysisLog, BacktestRun, Contest, SyncRun

ALIASES = {
    "lotofacil": ["lotofacil", "loto facil"],
    "megasena": ["mega-sena", "megasena", "mega sena", "mega"],
    "quina": ["quina"],
    "lotomania": ["lotomania", "loto mania"],
    "duplasena": ["dupla sena", "duplasena", "dupla-sena"],
    "diadesorte": ["dia de sorte", "diadesorte"],
    "timemania": ["timemania", "time mania"],
    "maismilionaria": ["+milionaria", "mais milionaria", "maismilionaria", "milionaria"],
}


def norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def detect_lottery(q: str) -> str | None:
    nq = norm(q)
    # ordem: nomes compostos primeiro ("dupla sena" contém "sena"; "+milionaria")
    for slug in ["diadesorte", "duplasena", "maismilionaria", "lotofacil", "lotomania", "timemania", "megasena", "quina"]:
        if any(a in nq for a in ALIASES[slug]):
            return slug
    return None


def _ints_after(pattern: str, q: str) -> list[int]:
    return [int(x) for x in re.findall(pattern, q)]


@dataclass
class Intent:
    name: str
    params: dict


def parse_intent(q: str) -> Intent:
    nq = norm(q)
    window = None
    m = re.search(r"ultim[oa]s?\s+(\d{1,4})\s+(concursos|sorteios|resultados|jogos)", nq)
    if m:
        window = int(m.group(1))
    bet = None
    m = re.search(r"(?:com|de|apostando)\s+(\d{1,2})\s+(?:dezenas|numeros)", nq)
    if m:
        bet = int(m.group(1))
    games = None
    m = re.search(r"(\d{1,3})\s+jogos", nq)
    if m:
        games = int(m.group(1))
    budget = None
    m = re.search(r"r\$\s*([\d\.]+(?:,\d{1,2})?)", nq)
    if m:
        budget = float(m.group(1).replace(".", "").replace(",", "."))
    p = {"window": window, "bet": bet, "games": games, "budget": budget}

    if re.search(r"\b(prever|preve|previsao|previsoes|vai sair|vao sair|proximo concurso|quentes?|frias?|palpites?|certeza)\b", nq):
        return Intent("prediction_question", p)
    if any(w in nq for w in ["probabilidade", "chance", "chances"]):
        p["hits"] = _ints_after(r"(\d{1,2})(?=\s*(?:,|e|ou|pontos|acertos|$))", nq)
        return Intent("probability", p)
    if "backtest" in nq or ("estrategia" in nq and any(w in nq for w in ["desempenho", "melhor", "performou", "resultado"])):
        return Intent("backtest", p)
    if any(w in nq for w in ["distribuir", "diversidade", "diversificar", "maximizar"]) and ("jogo" in nq):
        return Intent("diversify", p)
    if any(w in nq for w in ["custo", "custa", "cobertura", "orcamento"]):
        return Intent("cost", p)
    if "trio" in nq or "ternos" in nq:
        return Intent("combos", {**p, "size": 3})
    if re.search(r"pares de (dezenas|numeros)|duplas de", nq):
        return Intent("combos", {**p, "size": 2})
    if "par" in nq and ("impar" in nq or "pares e" in nq):
        return Intent("parity", p)
    if "atras" in nq or "intervalo" in nq:
        return Intent("delays", p)
    if "soma" in nq:
        return Intent("sums", p)
    if "faixa" in nq:
        return Intent("ranges", p)
    if "repet" in nq:
        return Intent("repetition", p)
    if "sequencia" in nq or "consecutiv" in nq:
        return Intent("consecutive", p)
    if any(w in nq for w in ["atualiza", "ultima coleta", "sincroniz", "fonte"]):
        return Intent("status", p)
    if any(w in nq for w in ["ultimo resultado", "ultimo concurso", "resultado do concurso", "ultimos resultados", "ultimo sorteio"]):
        m = re.search(r"concurso\s+(\d{1,5})", nq)
        return Intent("latest", {**p, "contest": int(m.group(1)) if m else None})
    if any(w in nq for w in ["frequen", "mais sorteada", "menos sorteada", "mais saem", "mais sairam", "mais frequentes"]):
        return Intent("frequency", p)
    return Intent("help", p)


class Intelligence:
    def __init__(self, session: Session):
        self.s = session

    # -------------------------------------------------------------- utilidades
    def _ds(self, slug: str) -> DrawSet:
        ds = load_drawset(self.s, slug)
        if len(ds) == 0:
            raise LookupError(f"Ainda não há concursos oficiais de {get_rules(slug).name} na base. "
                              "Execute a sincronização com a fonte oficial da Caixa.")
        return ds

    def _provenance(self, slug: str, ds: DrawSet | None, window: int | None = None) -> dict:
        last_sync = self.s.scalar(select(SyncRun).where(SyncRun.lottery == slug, SyncRun.status.in_(["ok", "partial"]))
                                  .order_by(SyncRun.finished_at.desc()).limit(1))
        used = ds.last(window) if (ds is not None and window) else ds
        return {
            "source": "Portal Loterias Caixa (API pública oficial)",
            "last_sync_at": last_sync.finished_at.isoformat() if last_sync and last_sync.finished_at else None,
            "contests_used": None if used is None or not len(used) else
            {"from": int(used.contests[0]), "to": int(used.contests[-1]), "n": len(used)},
        }

    # -------------------------------------------------------------- entrada principal
    def ask(self, question: str, default_lottery: str = "lotofacil") -> dict:
        question = (question or "").strip()
        if not question or len(question) > 500:
            raise ValueError("Pergunta vazia ou muito longa (máx. 500 caracteres).")
        slug = detect_lottery(question) or default_lottery
        rules = get_rules(slug)
        intent = parse_intent(question)
        handler = getattr(self, f"_h_{intent.name}")
        try:
            out = handler(rules, intent.params)
        except LookupError as e:
            out = {"answer": str(e), "data": None, "ds": None}
        ds = out.pop("ds", None)
        resp = {
            "question": question, "intent": intent.name, "lottery": slug, "lottery_name": rules.name,
            "answer": out["answer"], "data": out.get("data"), "chart": out.get("chart"),
            "provenance": self._provenance(slug, ds, out.pop("window_used", None)),
            "disclaimer": stats.DISCLAIMER, "generated_at": datetime.now(timezone.utc).isoformat(),
            "engine": "determinístico (consultas SQL + estatística + combinatória). Sem IA generativa.",
        }
        self.s.add(AnalysisLog(kind="question", lottery=slug, input=question, intent=intent.name,
                               data_until_contest=ds.last_contest if ds is not None else None,
                               output={k: resp[k] for k in ("answer", "intent", "provenance")}))
        self.s.commit()
        return resp

    # -------------------------------------------------------------- handlers
    def _h_help(self, rules: LotteryRules, p: dict) -> dict:
        return {"answer": (
            "Posso responder com base nos dados oficiais armazenados. Exemplos:\n"
            f"• Quais dezenas tiveram maior frequência nos últimos 100 concursos da {rules.name}?\n"
            "• Qual foi a distribuição de pares e ímpares?\n"
            "• Quais estratégias tiveram melhor desempenho no backtesting?\n"
            "• Como distribuir 20 jogos para maximizar a diversidade?\n"
            "• Qual a probabilidade de acertar 11, 12, 13, 14 ou 15 pontos na Lotofácil?\n"
            "• Qual o custo e a cobertura de 10 jogos com 16 dezenas?\n"
            "• Quais dezenas estão mais atrasadas? • Quais os trios mais frequentes? • Último resultado da Mega-Sena"),
            "data": {"lotteries": list(LOTTERIES)}}

    def _h_latest(self, rules, p):
        q = select(Contest).where(Contest.lottery == rules.slug)
        q = q.where(Contest.number == p["contest"]) if p.get("contest") else q.order_by(Contest.number.desc())
        c = self.s.scalar(q.limit(1))
        if not c:
            raise LookupError("Concurso não encontrado na base oficial armazenada.")
        nums = " ".join(f"{n:02d}" for n in c.numbers)
        txt = f"{rules.name} — concurso {c.number} ({c.draw_date:%d/%m/%Y}): {nums}."
        if c.numbers_second:
            txt += " 2º sorteio: " + " ".join(f"{n:02d}" for n in c.numbers_second) + "."
        if c.extras:
            txt += f" {rules.extra_name}: {', '.join(c.extras)}."
        txt += " Acumulou." if c.accumulated else ""
        prizes = [{"faixa": x.faixa, "description": x.description, "winners": x.winners, "value": x.prize_value} for x in c.prizes]
        return {"answer": txt, "data": {"contest": c.number, "numbers": c.numbers, "second": c.numbers_second,
                                        "extras": c.extras, "prizes": prizes, "prizes_complete": c.prizes_complete},
                "ds": self._ds(rules.slug)}

    def _h_frequency(self, rules, p):
        ds = self._ds(rules.slug)
        w = p.get("window")
        f = stats.frequency(ds.last(w))
        top = ", ".join(f"{x['number']:02d} ({x['count']}x)" for x in f["most"][:10])
        low = ", ".join(f"{x['number']:02d} ({x['count']}x)" for x in f["least"][:10])
        per = f"nos últimos {w} concursos" if w else "em todo o histórico"
        txt = (f"{rules.name}, {per} ({f['n_contests']} concursos, esperado {f['expected_per_number']:.1f} aparições por dezena):\n"
               f"Mais frequentes: {top}.\nMenos frequentes: {low}.\n"
               f"Teste qui-quadrado de uniformidade: {f['interpretation']}")
        return {"answer": txt, "data": f, "ds": ds, "window_used": w,
                "chart": {"type": "bar", "x": "number", "y": "count", "items": f["items"], "reference": f["expected_per_number"]}}

    def _h_prediction_question(self, rules, p):
        ds = self._ds(rules.slug)
        per = stats.frequency_persistence(ds, 100 if len(ds) >= 400 else max(10, len(ds) // 4))
        txt = ("O LotoMind não faz previsões de dezenas. Num sorteio justo cada combinação de "
               f"{rules.draw_size} dezenas tem probabilidade 1 em {rules.total_combinations:,}".replace(",", ".")
               + ", independentemente do histórico.\n"
               f"Teste empírico na base oficial — {per['interpretation']}\n"
               "O que é possível otimizar: orçamento, cobertura e diversidade da carteira de jogos (veja o Gerador).")
        return {"answer": txt, "data": per, "ds": ds}

    def _h_parity(self, rules, p):
        ds = self._ds(rules.slug)
        w = p.get("window")
        r = stats.parity(ds.last(w))
        lines = [f"{x['label']}: {x['observed']} ({x['observed_pct']*100:.1f}%) vs teórico {x['expected_pct']*100:.1f}%"
                 for x in r["distribution"] if x["observed"] or x["expected_pct"] > 0.005]
        pv = r["p_value"]
        txt = (f"Distribuição de pares/ímpares na {rules.name} ({'últimos ' + str(w) if w else 'todo o histórico'}):\n"
               + "\n".join(lines) + "\n" +
               (f"Aderência à distribuição hipergeométrica teórica: p = {pv:.3f} "
                + ("(compatível com o acaso)." if pv >= 0.05 else "(desvio significativo).") if pv is not None else ""))
        return {"answer": txt, "data": r, "ds": ds, "window_used": w,
                "chart": {"type": "bar_compare", "x": "label", "items": r["distribution"]}}

    def _h_delays(self, rules, p):
        ds = self._ds(rules.slug)
        r = stats.delays(ds)
        top = ", ".join(f"{x['number']:02d} ({x['current_delay']})" for x in r["items"][:10])
        txt = (f"Dezenas mais atrasadas na {rules.name} (em sorteios): {top}. Intervalo médio esperado: "
               f"{r['expected_gap']:.1f}.\n{r['note']}")
        return {"answer": txt, "data": r, "ds": ds}

    def _h_sums(self, rules, p):
        ds = self._ds(rules.slug)
        w = p.get("window")
        r = stats.sums(ds.last(w))
        txt = (f"Soma das dezenas na {rules.name}: média {r['mean']:.1f} (teórica {r['expected_mean']:.1f}), desvio "
               f"{r['std']:.1f} (teórico {r['expected_std']:.1f}); 80% dos sorteios entre {r['p10']:.0f} e {r['p90']:.0f}.")
        return {"answer": txt, "data": r, "ds": ds, "window_used": w, "chart": {"type": "histogram", "items": r["histogram"]}}

    def _h_ranges(self, rules, p):
        ds = self._ds(rules.slug)
        w = p.get("window")
        r = stats.ranges(ds.last(w))
        lines = [f"{x['range']}: média {x['mean']:.2f} por sorteio (teórico {x['expected_mean']:.2f})" for x in r["ranges"]]
        pats = ", ".join(f"{k} ({v}x)" for k, v in list(r["top_patterns"].items())[:5])
        return {"answer": "Distribuição por faixas:\n" + "\n".join(lines) + f"\nPadrões mais comuns: {pats}.",
                "data": r, "ds": ds, "window_used": w}

    def _h_repetition(self, rules, p):
        ds = self._ds(rules.slug)
        r = stats.repetition(ds)
        if r["mean"] is None:
            return {"answer": "Histórico insuficiente para medir repetição.", "data": r, "ds": ds}
        txt = (f"Repetição de dezenas entre concursos consecutivos na {rules.name}: média {r['mean']:.2f} "
               f"(teórica {r['expected_mean']:.2f}). Último concurso repetiu {r['last']}.")
        if r["p_value"] is not None:
            txt += f" p de aderência à distribuição teórica = {r['p_value']:.3f}."
        return {"answer": txt, "data": r, "ds": ds}

    def _h_consecutive(self, rules, p):
        ds = self._ds(rules.slug)
        r = stats.consecutive(ds)
        return {"answer": (f"{r['share_with_consecutive']*100:.1f}% dos sorteios tiveram ao menos um par consecutivo "
                           f"(teórico exato {r['expected_share_with_consecutive']*100:.1f}%)."), "data": r, "ds": ds}

    def _h_combos(self, rules, p):
        ds = self._ds(rules.slug)
        w = p.get("window")
        size = p["size"]
        r = stats.top_combinations(ds.last(w), size, 10)
        name = "Pares" if size == 2 else "Trios"
        items = "; ".join(f"{'-'.join(f'{n:02d}' for n in x['numbers'])} ({x['count']}x)" for x in r["items"])
        return {"answer": f"{name} mais frequentes: {items}. Esperado por combinação: {r['expected_per_combination']:.1f}. {r['note']}",
                "data": r, "ds": ds, "window_used": w}

    def _h_probability(self, rules, p):
        k = p.get("bet") or rules.bet_min
        pr = tier_probabilities(rules, k)
        wanted = set(p.get("hits") or [])
        lines = []
        for t in pr["tiers"]:
            if wanted and t["hits"] is not None and t["hits"] not in wanted:
                continue
            odds = f"1 em {t['odds_1_in']:,.0f}".replace(",", ".") if t["odds_1_in"] and t["odds_1_in"] >= 100 else \
                f"1 em {t['odds_1_in']:.2f}" if t["odds_1_in"] else "impossível"
            lines.append(f"{t['label']}: {odds} (exato {t['exact']})")
        txt = (f"Probabilidades exatas — {rules.name}, aposta de {k} dezenas (R$ {pr['cost']:.2f}, "
               f"{pr['simple_bets']} aposta(s) simples):\n" + "\n".join(lines) +
               f"\nQualquer prêmio: 1 em {pr['p_any_prize_odds_1_in']:.2f}. Acertos esperados: {pr['expected_hits']:.3f}.")
        return {"answer": txt, "data": pr}

    def _h_cost(self, rules, p):
        k = p.get("bet") or rules.bet_min
        n = p.get("games") or 10
        g = generate(GenerateRequest(rules.slug, "cobertura", n_games=n, numbers_per_game=k, budget=p.get("budget"),
                                     seed=2024, simulations=50_000), rules, None)
        pf, plan = g["portfolio"], g["plan"]
        txt = (f"{plan['n_games']} jogos de {k} dezenas na {rules.name}: custo R$ {plan['total_cost']:.2f} "
               f"(R$ {plan['cost_per_game']:.2f} cada). Estratégia de cobertura: {pf['distinct_numbers']}/{pf['universe']} "
               f"dezenas e {pf['pair_coverage']*100:.1f}% dos pares possíveis cobertos; sobreposição máxima {pf['max_overlap']}. "
               f"Chance simulada de ao menos um prêmio por concurso: {g['simulation']['p_at_least_one_prize']*100:.2f}%.")
        return {"answer": txt, "data": {"plan": plan, "portfolio": pf, "simulation": g["simulation"]}}

    def _h_diversify(self, rules, p):
        n = p.get("games") or 20
        k = p.get("bet") or rules.bet_min
        ds = self._ds(rules.slug)
        res = {}
        for strat in ("uniforme", "diversificacao", "cobertura"):
            g = generate(GenerateRequest(rules.slug, strat, n_games=n, numbers_per_game=k, diversification=0.9,
                                         seed=7, simulations=50_000), rules, ds)
            res[strat] = {"max_overlap": g["portfolio"]["max_overlap"], "mean_overlap": g["portfolio"]["mean_overlap"],
                          "pair_coverage": g["portfolio"]["pair_coverage"],
                          "p_at_least_one_prize": g["simulation"]["p_at_least_one_prize"], "games": g["games"]}
        best = max(res, key=lambda s: res[s]["p_at_least_one_prize"])
        lines = [f"{s}: sobreposição média {v['mean_overlap']:.2f}, máx {v['max_overlap']}, pares cobertos "
                 f"{v['pair_coverage']*100:.1f}%, P(≥1 prêmio) simulada {v['p_at_least_one_prize']*100:.2f}%"
                 for s, v in res.items()]
        txt = (f"Comparação para {n} jogos de {k} dezenas na {rules.name} (50.000 sorteios simulados cada):\n"
               + "\n".join(lines) + f"\nMaior chance de pelo menos um jogo premiado: '{best}'. O valor esperado é o "
               "mesmo para todas; a diversificação reduz jogos redundantes e a variância.")
        return {"answer": txt, "data": {"comparison": {s: {k2: v2 for k2, v2 in v.items() if k2 != "games"} for s, v in res.items()},
                                        "recommended": best, "games": res[best]["games"]}, "ds": ds}

    def _h_backtest(self, rules, p):
        ds = self._ds(rules.slug)
        run = self.s.scalar(select(BacktestRun).where(BacktestRun.lottery == rules.slug)
                            .order_by(BacktestRun.created_at.desc()).limit(1))
        if run is None or run.data_until_contest != ds.last_contest:
            result = run_backtest(BacktestRequest(rules.slug, ["historica", "par_impar", "faixas", "diversificacao", "cobertura", "hibrida"],
                                                  n_games=10, test_contests=60, repetitions=1), ds)
            run = BacktestRun(lottery=rules.slug, params=result["params"], data_until_contest=ds.last_contest, result=result)
            self.s.add(run)
            self.s.commit()
        r = run.result
        rank = sorted(r["strategies"].items(), key=lambda kv: -kv[1]["mean_hits"])
        lines = [f"{v['name']}: média {v['mean_hits']:.3f} acertos/jogo, prêmio em {v['contest_prize_rate']*100:.0f}% dos "
                 f"concursos, ROI {v['roi']*100:.1f}%" + (f", p vs uniforme (Bonferroni) {v['p_vs_uniform_bonferroni']:.2f}"
                                                          if "p_vs_uniform_bonferroni" in v else "") for _, v in rank]
        txt = (f"Backtesting walk-forward da {rules.name}, concursos {r['test_range']['from']}–{r['test_range']['to']} "
               f"(média teórica {r['theoretical_mean_hits']:.3f}):\n" + "\n".join(lines) +
               f"\n{r['conclusion']}\nOverfitting: {r['overfitting']['interpretation']}")
        return {"answer": txt, "data": r, "ds": ds}

    def _h_status(self, rules, p):
        ds = load_drawset(self.s, rules.slug)
        last = self.s.scalar(select(SyncRun).where(SyncRun.lottery == rules.slug).order_by(SyncRun.started_at.desc()).limit(1))
        if last is None:
            return {"answer": f"Nenhuma coleta registrada para {rules.name}.", "data": None, "ds": ds}
        txt = (f"{rules.name}: {len(ds)} concursos armazenados (último {ds.last_contest}). Última coleta "
               f"{last.started_at:%d/%m/%Y %H:%M} UTC — status {last.status}. {last.message or ''}")
        return {"answer": txt, "data": {"status": last.status, "message": last.message}, "ds": ds}


def build_report(s: Session, slug: str) -> dict:
    """Relatório explicativo automático (registrado em analysis_logs)."""
    rules = get_rules(slug)
    ds = load_drawset(s, slug)
    if not len(ds):
        raise LookupError("Sem dados oficiais para gerar relatório.")
    f_all, f100 = stats.frequency(ds), stats.frequency(ds.last(100))
    per = stats.frequency_persistence(ds, 100 if len(ds) >= 400 else max(10, len(ds) // 4))
    par, sm, rep = stats.parity(ds), stats.sums(ds), stats.repetition(ds)
    bt = s.scalar(select(BacktestRun).where(BacktestRun.lottery == slug).order_by(BacktestRun.created_at.desc()).limit(1))
    sections = [
        {"title": "Base de dados", "body": f"{len(ds)} concursos oficiais ({int(ds.contests[0])}–{ds.last_contest})."},
        {"title": "Frequência histórica", "body": f"Mais frequentes: {', '.join(str(x['number']) for x in f_all['most'][:6])}. "
                                                  f"{f_all['interpretation']}"},
        {"title": "Últimos 100 concursos", "body": f"Mais frequentes: {', '.join(str(x['number']) for x in f100['most'][:6])}. "
                                                   f"{f100['interpretation']}"},
        {"title": "Capacidade preditiva", "body": per["interpretation"]},
        {"title": "Pares e ímpares", "body": f"Média {par['mean_evens']:.2f} pares por sorteio (teórico {par['expected_mean_evens']:.2f})."
                                             + (f" p = {par['p_value']:.3f}." if par["p_value"] is not None else "")},
        {"title": "Soma", "body": f"Média {sm['mean']:.1f} (teórica {sm['expected_mean']:.1f})."},
        {"title": "Repetição", "body": f"Média {rep['mean']:.2f} dezenas repetidas do concurso anterior (teórica {rep['expected_mean']:.2f})."
         if rep["mean"] is not None else "—"},
        {"title": "Validação de estratégias", "body": bt.result["conclusion"] if bt else
         "Nenhum backtesting executado ainda para esta modalidade."},
    ]
    rep_out = {"lottery": slug, "name": rules.name, "data_until_contest": ds.last_contest, "sections": sections,
               "disclaimer": stats.DISCLAIMER, "generated_at": datetime.now(timezone.utc).isoformat()}
    s.add(AnalysisLog(kind="report", lottery=slug, input="auto-report", intent="report",
                      data_until_contest=ds.last_contest, output=rep_out))
    s.commit()
    return rep_out
