import numpy as np
import pytest

from app.backtest.engine import BacktestRequest, run_backtest
from app.generator import strategies as S
from app.generator.service import GenerateRequest, generate, plan_budget
from app.generator.strategies import max_overlap_allowed
from app.lotteries.rules import LOTTERIES, get_rules

from .test_stats import random_ds


@pytest.mark.parametrize("slug", list(LOTTERIES))
@pytest.mark.parametrize("strategy", list(S.GENERATORS))
def test_all_strategies_produce_valid_unique_games(slug, strategy):
    r = get_rules(slug)
    res = generate(GenerateRequest(slug, strategy, n_games=8, seed=3, simulations=2000), r, random_ds(slug, 80))
    games = [tuple(g["numbers"]) for g in res["games"]]
    assert len(games) == 8 and len(set(games)) == 8
    for g in games:
        assert len(g) == r.bet_min and len(set(g)) == len(g)
        assert all(r.min_number <= x <= r.max_number for x in g)
        assert list(g) == sorted(g)
    if slug == "maismilionaria":
        assert all(len(g["extras"]) == 2 and all(1 <= t <= 6 for t in g["extras"]) for g in res["games"])


def test_seed_reproducible():
    r = get_rules("megasena")
    a = generate(GenerateRequest("megasena", "hibrida", n_games=5, seed=42, simulations=1000), r, None)
    b = generate(GenerateRequest("megasena", "hibrida", n_games=5, seed=42, simulations=1000), r, None)
    assert [g["numbers"] for g in a["games"]] == [g["numbers"] for g in b["games"]]


def test_budget_planning():
    r = get_rules("megasena")
    p = plan_budget(r, 6, None, 100.0)
    assert p["n_games"] == 16 and p["total_cost"] == 96.0 and p["leftover"] == 4.0
    with pytest.raises(ValueError):
        plan_budget(r, 7, None, 30.0)


def test_diversification_respects_overlap_limit():
    r = get_rules("lotofacil")
    res = generate(GenerateRequest("lotofacil", "diversificacao", n_games=15, diversification=1.0, seed=1, simulations=2000), r, None)
    assert res["portfolio"]["max_overlap"] <= max_overlap_allowed(r, 15, 1.0) or res["notes"]


def test_diversified_portfolio_beats_redundant_one():
    """Carteira diversificada tem maior P(≥1 prêmio) que jogos quase idênticos (mesmo custo)."""
    from app.generator.service import simulate_portfolio
    r = get_rules("lotofacil")
    rng = np.random.default_rng(0)
    base = np.arange(1, 16)
    redundant = [np.sort(np.concatenate([base[:14], [16 + i]])) for i in range(10)]
    div = generate(GenerateRequest("lotofacil", "diversificacao", n_games=10, diversification=1.0, seed=2, simulations=2000), r, None)
    diverse = [np.array(g["numbers"]) for g in div["games"]]
    p_red = simulate_portfolio(r, redundant, [None] * 10, 40000, rng)["p_at_least_one_prize"]
    p_div = simulate_portfolio(r, diverse, [None] * 10, 40000, rng)["p_at_least_one_prize"]
    assert p_div > p_red + 0.1


def test_backtest_uses_only_past(monkeypatch):
    seen = []
    orig = S.GENERATORS["historica"]

    def spy(ctx):
        seen.append(ctx.history.last_contest)
        return orig(ctx)
    monkeypatch.setitem(S.GENERATORS, "historica", spy)
    ds = random_ds("megasena", 120)
    res = run_backtest(BacktestRequest("megasena", ["historica"], n_games=2, test_contests=20, repetitions=1), ds)
    targets = list(range(res["test_range"]["from"], res["test_range"]["to"] + 1))
    assert seen == [t - 1 for t in targets]          # histórico termina exatamente antes do alvo


def test_backtest_uniform_matches_theory():
    ds = random_ds("lotofacil", 400)
    res = run_backtest(BacktestRequest("lotofacil", ["historica"], n_games=10, test_contests=200, repetitions=2), ds)
    u = res["strategies"]["uniforme"]
    assert abs(u["mean_hits"] - res["theoretical_mean_hits"]) < 0.1
    assert "conclusion" in res and res["overfitting"]["n_strategies"] == 2


def test_backtest_rejects_bad_input():
    with pytest.raises(ValueError):
        run_backtest(BacktestRequest("megasena", ["inexistente"]), random_ds("megasena", 100))
    with pytest.raises(ValueError):
        run_backtest(BacktestRequest("megasena"), random_ds("megasena", 20))
