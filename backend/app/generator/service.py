"""Orquestra a geração: orçamento -> nº de jogos, estratégia, métricas de carteira e simulação."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from math import comb

import numpy as np

from ..analytics.data import DrawSet
from ..analytics.probability import tier_probabilities
from ..analytics.stats import range_bounds
from ..lotteries.rules import LotteryRules
from .strategies import GENERATORS, STRATEGIES, GenContext, generate_extras


@dataclass
class GenerateRequest:
    lottery: str
    strategy: str = "hibrida"
    n_games: int | None = None
    numbers_per_game: int | None = None
    budget: float | None = None
    diversification: float = 0.5
    extras_per_game: int = 0
    seed: int | None = None
    simulations: int = 100_000


def plan_budget(rules: LotteryRules, k: int, n_games: int | None, budget: float | None, extras: int = 0) -> dict:
    cost = rules.bet_cost(k, extras)
    if budget is not None:
        if budget < cost:
            raise ValueError(f"Orçamento R$ {budget:.2f} insuficiente: cada jogo de {k} dezenas custa R$ {cost:.2f}.")
        affordable = int(budget // cost)
        n = min(n_games, affordable) if n_games else affordable
    else:
        n = n_games or 1
    return {"cost_per_game": cost, "n_games": n, "total_cost": round(cost * n, 2),
            "leftover": None if budget is None else round(budget - cost * n, 2)}


def game_profile(rules: LotteryRules, g: np.ndarray, history: DrawSet | None, freq: np.ndarray | None) -> dict:
    ev = int((g % 2 == 0).sum())
    prof = {
        "numbers": [int(x) for x in g], "evens": ev, "odds": len(g) - ev, "sum": int(g.sum()),
        "ranges": [{"range": f"{lo:02d}-{hi:02d}", "count": int(((g >= lo) & (g <= hi)).sum())} for lo, hi in range_bounds(rules)],
        "consecutive_pairs": int((np.diff(g) == 1).sum()),
    }
    if history is not None and len(history) and freq is not None:
        rows = history.all_draw_rows()
        ind = history.indicator(rows)
        hits = ind[:, g - rules.min_number].sum(axis=1)
        sums = rows.sum(axis=1)
        prize_floor = min(t.hits for t in rules.tiers if t.hits > 0)
        prof["history"] = {
            "mean_number_frequency_pct": float(freq[g - rules.min_number].mean() / len(rows)),
            "sum_percentile": float((sums < g.sum() * rules.draw_size / len(g)).mean()) if len(g) == rules.draw_size else None,
            "max_hits_in_history": int(hits.max()),
            "past_draws_with_prize_level_hits": int((hits >= prize_floor).sum()),
            "n_draws": int(len(rows)),
            "note": "Descritivo: quantas vezes este jogo teria atingido faixas no passado. Não indica desempenho futuro.",
        }
    return prof


def portfolio_metrics(rules: LotteryRules, games: list[np.ndarray]) -> dict:
    n = len(games)
    G = np.zeros((n, rules.universe), dtype=np.int16)
    for i, g in enumerate(games):
        G[i, g - rules.min_number] = 1
    ov = G @ G.T
    iu = np.triu_indices(n, 1)
    pair_ov = ov[iu] if n > 1 else np.array([0])
    k = len(games[0])
    pairs = set()
    for g in games:
        pairs.update(combinations(g.tolist(), 2))
    usage = G.sum(axis=0)
    redundant = [{"a": int(a), "b": int(b), "overlap": int(ov[a, b])} for a, b in zip(*iu) if ov[a, b] >= max(k - 2, 1)][:20]
    return {
        "n_games": n, "distinct_numbers": int((usage > 0).sum()), "universe": rules.universe,
        "number_coverage": float((usage > 0).mean()),
        "pairs_covered": len(pairs), "pairs_possible": comb(rules.universe, 2),
        "pair_coverage": len(pairs) / comb(rules.universe, 2),
        "max_overlap": int(pair_ov.max()), "mean_overlap": float(pair_ov.mean()),
        "expected_overlap_random": k * k / rules.universe,
        "usage_cv": float(usage.std() / usage.mean()) if usage.mean() else 0.0,
        "redundant_pairs": redundant,
        "diversity_score": float(1 - pair_ov.mean() / k) if k else 0.0,
    }


def simulate_portfolio(rules: LotteryRules, games: list[np.ndarray], extras: list[list[int] | None],
                       simulations: int, rng: np.random.Generator, chunk: int = 20_000) -> dict:
    """Monte Carlo com sorteios uniformes (simulados, NÃO oficiais) para medir a carteira inteira."""
    N, d = rules.universe, rules.draw_size
    G = np.zeros((len(games), N), dtype=np.int16)
    for i, g in enumerate(games):
        G[i, g - rules.min_number] = 1
    prize_hits = np.array(sorted({t.hits for t in rules.tiers}))
    any_prize = 0
    prized_games_total = 0
    best_hist = np.zeros(d + 1, dtype=np.int64)
    done = 0
    if rules.slug == "maismilionaria":
        trevo_sets = [set(e or []) for e in extras]
    while done < simulations:
        s = min(chunk, simulations - done)
        def draw_matrix():
            idx = np.argpartition(rng.random((s, N)), d, axis=1)[:, :d]
            D = np.zeros((s, N), dtype=np.int16)
            D[np.arange(s)[:, None], idx] = 1
            return D
        H = draw_matrix() @ G.T                               # (s, games) acertos
        if rules.slug == "maismilionaria":
            tre = np.argpartition(rng.random((s, 6)), 2, axis=1)[:, :2] + 1
            th = np.stack([np.isin(tre, list(ts)).sum(axis=1) for ts in trevo_sets], axis=1)
            win = (H >= 4) | ((H >= 2) & (th >= 1))
        else:
            win = np.isin(H, prize_hits)
            if rules.draws_per_contest == 2:
                H2 = draw_matrix() @ G.T
                win |= np.isin(H2, prize_hits)
                H = np.maximum(H, H2)
        any_prize += int(win.any(axis=1).sum())
        prized_games_total += int(win.sum())
        best = H.max(axis=1)
        best_hist += np.bincount(np.minimum(best, d), minlength=d + 1)
        done += s
    return {
        "simulations": simulations, "data_kind": "SIMULADO (sorteios uniformes gerados por computador)",
        "p_at_least_one_prize": any_prize / simulations,
        "expected_prized_games": prized_games_total / simulations,
        "best_hits_distribution": {str(i): float(c / simulations) for i, c in enumerate(best_hist) if c},
        "std_error": float(np.sqrt(max(any_prize / simulations * (1 - any_prize / simulations), 1e-12) / simulations)),
    }


def generate(req: GenerateRequest, rules: LotteryRules, history: DrawSet | None) -> dict:
    if req.strategy not in GENERATORS:
        raise ValueError(f"Estratégia inválida. Opções: {', '.join(GENERATORS)}")
    if not 0 <= req.diversification <= 1:
        raise ValueError("Nível de diversificação deve estar entre 0 e 1.")
    k = req.numbers_per_game or rules.bet_min
    extras_k = req.extras_per_game or rules.extra_bet_min
    rules.validate_bet_size(k, extras_k if rules.slug == "maismilionaria" else 0)
    plan = plan_budget(rules, k, req.n_games, req.budget, extras_k if rules.slug == "maismilionaria" else 0)
    n = plan["n_games"]
    if n < 1 or n > 500:
        raise ValueError("Quantidade de jogos deve ficar entre 1 e 500.")
    seed = req.seed if req.seed is not None else int(np.random.SeedSequence().entropy % (2**31))
    rng = np.random.default_rng(seed)
    ctx = GenContext(rules, k, n, rng, history, req.diversification, extras_k)
    games = GENERATORS[req.strategy](ctx)
    extras = generate_extras(rules, n, extras_k, rng)

    freq = None
    if history is not None and len(history):
        rows = history.all_draw_rows()
        freq = np.bincount((rows - rules.min_number).ravel(), minlength=rules.universe)
    probs = tier_probabilities(rules, k, extras_k if rules.slug == "maismilionaria" else 0)
    sims = max(1000, min(req.simulations, 1_000_000))
    out_games = []
    for g, e in zip(games, extras):
        p = game_profile(rules, g, history, freq)
        p["extras"] = e
        p["cost"] = plan["cost_per_game"]
        p["strategy"] = req.strategy
        out_games.append(p)
    extra_notes = []
    if rules.slug == "timemania":
        extra_notes.append("Escolha o Time do Coração no volante: qualquer time tem probabilidade 1/80.")
    return {
        "lottery": rules.slug, "strategy": req.strategy, "strategy_info": STRATEGIES[req.strategy], "seed": seed,
        "numbers_per_game": k, "plan": plan, "games": out_games,
        "probabilities_per_game": probs,
        "portfolio": portfolio_metrics(rules, games),
        "simulation": simulate_portfolio(rules, games, extras, sims, rng),
        "history_until_contest": history.last_contest if history is not None else None,
        "notes": ctx.notes + extra_notes,
        "justification": justification(rules, req.strategy, k, n, plan, probs),
    }


def justification(rules: LotteryRules, strategy: str, k: int, n: int, plan: dict, probs: dict) -> list[str]:
    total = rules.total_combinations
    lines = [
        f"Cada jogo de {k} dezenas equivale a {probs['simple_bets']} aposta(s) simples e custa R$ {plan['cost_per_game']:.2f}.",
        f"Existem {total:,} combinações possíveis na {rules.name}; todas têm a mesma probabilidade num sorteio justo.".replace(",", "."),
        f"Probabilidade de qualquer prêmio por jogo: {probs['p_any_prize']:.6f} (1 em {probs['p_any_prize_odds_1_in']:.1f}).",
        f"Estratégia '{STRATEGIES[strategy]['name']}': {STRATEGIES[strategy]['description']}",
        "O valor esperado por real apostado é idêntico para qualquer estratégia; o que muda é a sobreposição entre jogos "
        "e, portanto, a chance de ter pelo menos um jogo premiado e a variância do resultado.",
    ]
    if n > 1:
        lines.append(f"{n} jogos distintos: o gerador garante ausência de duplicatas e mede a redundância da carteira.")
    return lines
