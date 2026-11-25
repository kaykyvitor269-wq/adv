"""Backtesting walk-forward.

Para cada concurso-alvo t, a estratégia só enxerga concursos < t (DrawSet.until). Os jogos
gerados são apurados contra o resultado OFICIAL de t e o rateio OFICIAL daquele concurso.
Comparação: linha de base uniforme (mesmas condições) + valor teórico exato (hipergeométrico).
Overfitting: o período de teste é dividido em duas metades; a "melhor" estratégia da 1ª
metade é reavaliada na 2ª. Testes múltiplos corrigidos por Bonferroni.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
from scipy import stats as sps

from ..analytics.data import DrawSet
from ..analytics.probability import hits_distribution
from ..analytics.scoring import payout, prize_counts
from ..generator.strategies import GENERATORS, STRATEGIES, GenContext, generate_extras


@dataclass
class BacktestRequest:
    lottery: str
    strategies: list[str] = field(default_factory=lambda: ["uniforme", "historica", "hibrida", "cobertura"])
    n_games: int = 10
    numbers_per_game: int | None = None
    test_contests: int = 100
    train_window: int | None = None
    repetitions: int = 3
    diversification: float = 0.5
    seed: int = 12345


LIMITS = {"n_games": 50, "test_contests": 500, "repetitions": 10}


def _extras_of(ds: DrawSet, i: int) -> list[int] | None:
    e = ds.extras[i]
    if not e:
        return None
    if ds.rules.slug == "maismilionaria":
        return [int(x) for x in e]
    if ds.rules.slug == "diadesorte":
        from ..collector.caixa_client import month_index
        m = month_index(e[0])
        return [m] if m else None
    return None


def run_backtest(req: BacktestRequest, ds: DrawSet) -> dict:
    rules = ds.rules
    k = req.numbers_per_game or rules.bet_min
    extras_k = rules.extra_bet_min if rules.slug == "maismilionaria" else 0
    rules.validate_bet_size(k, extras_k)
    for name, lim in LIMITS.items():
        if getattr(req, name) > lim or getattr(req, name) < 1:
            raise ValueError(f"{name} deve estar entre 1 e {lim}.")
    strategies = list(dict.fromkeys(["uniforme"] + [s for s in req.strategies]))
    for s in strategies:
        if s not in GENERATORS:
            raise ValueError(f"Estratégia inválida: {s}")
    min_train = 30
    if len(ds) < min_train + 10:
        raise ValueError(f"Histórico insuficiente: {len(ds)} concursos (mínimo {min_train + 10}).")
    T = min(req.test_contests, len(ds) - min_train)
    test_idx = list(range(len(ds) - T, len(ds)))
    cost = rules.bet_cost(k, extras_k)
    t0 = time.time()

    per: dict[str, dict] = {}
    for si, strat in enumerate(strategies):
        hits_all, contest_any, contest_pay, unknown_jackpots, hits_by_half = [], [], [], 0, ([], [])
        contest_sum = np.zeros(T)          # soma de acertos por concurso (agregada sobre jogos e repetições)
        tier_counts: dict[int, int] = {}
        for rep in range(req.repetitions):
            rng = np.random.default_rng([req.seed, si, rep])
            for pos, i in enumerate(test_idx):
                hist = ds.slice(0, i)                      # somente o passado
                if req.train_window:
                    hist = hist.last(req.train_window)
                ctx = GenContext(rules, k, req.n_games, rng, hist, req.diversification, extras_k)
                games = GENERATORS[strat](ctx)
                gex = generate_extras(rules, req.n_games, extras_k, rng)
                draw = ds.draws[i]
                second = ds.second[i] if ds.second is not None else None
                dex = _extras_of(ds, i)
                any_win, pay = False, 0.0
                for g, ge in zip(games, gex):
                    counts, _ = prize_counts(rules, g, draw, second, ge, dex)
                    m = len(set(g.tolist()) & set(draw.tolist()))
                    hits_all.append(m)
                    contest_sum[pos] += m
                    hits_by_half[0 if pos < T // 2 else 1].append(m)
                    if counts:
                        any_win = True
                        for f, c in counts.items():
                            tier_counts[f] = tier_counts.get(f, 0) + c
                        v, unk = payout(counts, ds.prizes[i])
                        pay += v
                        unknown_jackpots += unk
                contest_any.append(any_win)
                contest_pay.append(pay)
        hits = np.array(hits_all)
        spent = cost * req.n_games * len(contest_pay)
        per[strat] = {
            "name": STRATEGIES[strat]["name"],
            "mean_hits": float(hits.mean()), "std_hits": float(hits.std(ddof=1)) if len(hits) > 1 else 0.0,
            "hits_distribution": {str(v): int(c) for v, c in zip(*np.unique(hits, return_counts=True))},
            "contest_prize_rate": float(np.mean(contest_any)),
            "tier_counts": {str(f): c for f, c in sorted(tier_counts.items())},
            "total_cost": round(spent, 2), "total_payout": round(float(sum(contest_pay)), 2),
            "roi": float(sum(contest_pay) / spent - 1) if spent else None,
            "unvalued_prizes": int(unknown_jackpots),
            "_hits": hits, "_halves": (np.array(hits_by_half[0]), np.array(hits_by_half[1])),
            "_contest_means": contest_sum / (req.n_games * req.repetitions),
        }

    # ------------------------------------------------- comparação estatística
    dist = hits_distribution(rules, k)
    exp_mean = sum(m * float(p) for m, p in dist.items())
    exp_var = sum(m * m * float(p) for m, p in dist.items()) - exp_mean ** 2
    n_tests = max(1, len(strategies) - 1)
    # Unidade estatística = CONCURSO. Jogos do mesmo concurso compartilham o mesmo sorteio e não são
    # independentes; por isso os testes usam a média por concurso (T observações) e, contra a
    # uniforme, um teste t PAREADO por concurso (mesmos sorteios para ambas).
    base_c = per["uniforme"]["_contest_means"]
    for strat, r in per.items():
        r.pop("_hits")
        h1, h2 = r.pop("_halves")
        cm = r.pop("_contest_means")
        se = cm.std(ddof=1) / np.sqrt(len(cm)) if len(cm) > 1 else 0.0
        z = (cm.mean() - exp_mean) / se if se > 0 else 0.0
        r["z_vs_theory"] = float(z)
        r["p_vs_theory"] = float(2 * sps.t.sf(abs(z), max(len(cm) - 1, 1)))
        r["mean_hits_ci95"] = float(1.96 * se)
        if strat != "uniforme":
            diff = cm - base_c
            t = sps.ttest_rel(cm, base_c) if diff.std() > 0 else None
            pv = float(t.pvalue) if t is not None else 1.0
            r["diff_vs_uniform"] = float(diff.mean())
            r["p_vs_uniform"] = pv
            r["p_vs_uniform_bonferroni"] = float(min(1.0, pv * n_tests))
            r["significant"] = bool(r["p_vs_uniform_bonferroni"] < 0.05)
        r["first_half_mean"] = float(h1.mean()) if len(h1) else None
        r["second_half_mean"] = float(h2.mean()) if len(h2) else None

    best_first = max(per, key=lambda s: per[s]["first_half_mean"] or 0)
    ranking_second = sorted(per, key=lambda s: -(per[s]["second_half_mean"] or 0))
    overfit = {
        "best_in_first_half": best_first,
        "its_rank_in_second_half": ranking_second.index(best_first) + 1,
        "n_strategies": len(per),
        "first_half_mean": per[best_first]["first_half_mean"],
        "second_half_mean": per[best_first]["second_half_mean"],
        "degradation": (per[best_first]["first_half_mean"] or 0) - (per[best_first]["second_half_mean"] or 0),
        "interpretation": (
            "A estratégia vencedora na 1ª metade não manteve a liderança na 2ª — padrão típico de ruído/overfitting."
            if ranking_second.index(best_first) > 0 else
            "A estratégia vencedora manteve a liderança, mas verifique a significância estatística antes de concluir algo."),
    }
    sig = [s for s, r in per.items() if r.get("significant")]
    better = [s for s in sig if per[s]["diff_vs_uniform"] > 0]
    worse = [s for s in sig if per[s]["diff_vs_uniform"] <= 0]
    if not sig:
        conclusion = ("Nenhuma estratégia diferiu da geração uniforme com significância estatística (teste pareado por "
                      "concurso, correção de Bonferroni). As diferenças observadas são compatíveis com variação aleatória.")
    else:
        parts = []
        if better:
            parts.append("acima da uniforme: " + ", ".join(per[s]["name"] for s in better))
        if worse:
            parts.append("abaixo da uniforme: " + ", ".join(per[s]["name"] for s in worse))
        conclusion = ("Diferença nominalmente significativa (" + "; ".join(parts) + "). Com muitos testes, falsos "
                      "positivos são esperados: repita com outra semente e outro período antes de qualquer conclusão. "
                      "Restringir o perfil dos jogos altera a correlação com o sorteio, não a média esperada de longo prazo.")
    return {
        "lottery": rules.slug, "params": {**req.__dict__, "numbers_per_game": k, "strategies": strategies},
        "test_range": {"from": int(ds.contests[test_idx[0]]), "to": int(ds.contests[test_idx[-1]]), "n": T},
        "cost_per_game": cost, "theoretical_mean_hits": exp_mean, "theoretical_std_hits": float(np.sqrt(exp_var)),
        "strategies": per, "overfitting": overfit, "conclusion": conclusion,
        "methodology": [
            "Validação temporal walk-forward: para o concurso t só são usados concursos anteriores a t.",
            "Jogos apurados contra o resultado e o rateio OFICIAIS de cada concurso.",
            "Custo calculado com o preço atual de referência (preços históricos eram diferentes); prêmios em valores nominais.",
            "Faixas acumuladas (sem ganhadores) não têm valor observável e são contadas em 'unvalued_prizes'.",
            "Timemania: prêmio do Time do Coração não é simulado.",
            f"Unidade estatística: concurso (jogos do mesmo concurso são correlacionados). Testes: t contra a média teórica "
            f"exata ({exp_mean:.4f}) e t pareado contra a uniforme nos mesmos concursos, com Bonferroni (×{n_tests}).",
        ],
        "elapsed_seconds": round(time.time() - t0, 2),
        "data_until_contest": ds.last_contest,
    }
