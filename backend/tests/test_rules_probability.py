from fractions import Fraction
from math import comb

import numpy as np
import pytest

from app.analytics.probability import hits_distribution, tier_probabilities
from app.lotteries.rules import LOTTERIES, get_rules

# Probabilidades oficiais de acerto máximo (aposta mínima) divulgadas pela Caixa
OFFICIAL_JACKPOT_ODDS = {
    "megasena": 50_063_860, "lotofacil": 3_268_760, "quina": 24_040_016, "lotomania": 11_372_635,
    "duplasena": 15_890_700, "diadesorte": 2_629_575, "timemania": 26_472_637, "maismilionaria": 238_360_500,
}


@pytest.mark.parametrize("slug", list(LOTTERIES))
def test_distribution_sums_to_one(slug):
    r = get_rules(slug)
    for k in range(r.bet_min, r.bet_max + 1):
        assert sum(hits_distribution(r, k).values()) == Fraction(1)


@pytest.mark.parametrize("slug,odds", OFFICIAL_JACKPOT_ODDS.items())
def test_jackpot_odds_match_official(slug, odds):
    r = get_rules(slug)
    p = tier_probabilities(r, r.bet_min, 2 if slug == "maismilionaria" else 0)
    # A Caixa ora trunca, ora arredonda a razão publicada: tolerância de 1
    assert abs(p["tiers"][0]["odds_1_in"] - odds) < 1


def test_megasena_known_tiers():
    p = tier_probabilities(get_rules("megasena"), 6)
    odds = [round(t["odds_1_in"]) for t in p["tiers"]]
    assert odds == [50_063_860, 154_518, 2_332]


def test_lotofacil_known_tiers():
    p = tier_probabilities(get_rules("lotofacil"), 15)
    assert [round(t["odds_1_in"], 0) for t in p["tiers"]] == [3268760, 21792, 692, 60, 11]


def test_multiple_bet_improves_odds_proportionally():
    r = get_rules("megasena")
    p7 = tier_probabilities(r, 7)
    assert p7["simple_bets"] == 7
    assert round(p7["tiers"][0]["odds_1_in"]) == round(50_063_860 / 7)


def test_costs():
    assert get_rules("megasena").bet_cost(6) == 6.00
    assert get_rules("megasena").bet_cost(7) == 42.00
    assert get_rules("lotofacil").bet_cost(16) == 56.00
    assert get_rules("maismilionaria").bet_cost(7, 3) == 7 * 3 * 6.00
    with pytest.raises(ValueError):
        get_rules("megasena").bet_cost(21)
    with pytest.raises(ValueError):
        get_rules("lotomania").bet_cost(49)


def test_validate_numbers():
    r = get_rules("megasena")
    assert r.validate_numbers([6, 5, 4, 3, 2, 1], 6) == [1, 2, 3, 4, 5, 6]
    with pytest.raises(ValueError):
        r.validate_numbers([1, 1, 2, 3, 4, 5])
    with pytest.raises(ValueError):
        r.validate_numbers([0, 1, 2, 3, 4, 5])
    assert get_rules("lotomania").validate_numbers([0, 99]) == [0, 99]


def test_monte_carlo_agrees_with_exact():
    r = get_rules("quina")
    rng = np.random.default_rng(0)
    game = set(range(1, 6))
    S = 200_000
    draws = np.argpartition(rng.random((S, 80)), 5, axis=1)[:, :5] + 1
    hits = np.isin(draws, list(game)).sum(axis=1)
    p2 = float(hits_distribution(r, 5)[2])
    assert abs((hits == 2).mean() - p2) < 4 * np.sqrt(p2 * (1 - p2) / S)


def test_total_combinations():
    assert get_rules("megasena").total_combinations == comb(60, 6)
    assert get_rules("maismilionaria").total_combinations == comb(50, 6) * comb(6, 2)


def test_database_url_normalization(monkeypatch):
    from app.core import config
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h:5432/db?sslmode=require")
    assert config._database_url() == "postgresql+psycopg://u:p@h:5432/db?sslmode=require"
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    assert config._database_url() == "postgresql+psycopg://u:p@h/db"
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@h/db")
    assert config._database_url() == "postgresql+psycopg://u:p@h/db"
    monkeypatch.delenv("DATABASE_URL")
    assert config._database_url().startswith("sqlite")
