from itertools import combinations
from collections import Counter

import numpy as np

from app.analytics import stats
from app.analytics.data import drawset_from_arrays


def random_ds(slug="megasena", n=500, seed=1):
    from app.lotteries.rules import get_rules
    r = get_rules(slug)
    rng = np.random.default_rng(seed)
    draws = [rng.choice(np.arange(r.min_number, r.max_number + 1), r.draw_size, replace=False).tolist() for _ in range(n)]
    second = None
    if r.draws_per_contest == 2:
        second = [rng.choice(np.arange(r.min_number, r.max_number + 1), r.draw_size, replace=False).tolist() for _ in range(n)]
    return drawset_from_arrays(slug, draws, second)


def test_frequency_counts_exact():
    ds = drawset_from_arrays("megasena", [[1, 2, 3, 4, 5, 6], [1, 2, 3, 7, 8, 9]])
    f = stats.frequency(ds)
    c = {x["number"]: x["count"] for x in f["items"]}
    assert c[1] == 2 and c[7] == 1 and c[60] == 0 and sum(c.values()) == 12


def test_uniform_data_passes_chi2():
    f = stats.frequency(random_ds(n=2000))
    assert f["p_value"] > 0.001


def test_delays():
    ds = drawset_from_arrays("megasena", [[1, 2, 3, 4, 5, 6], [7, 8, 9, 10, 11, 12], [1, 8, 20, 30, 40, 50]])
    d = {x["number"]: x for x in stats.delays(ds)["items"]}
    assert d[1]["current_delay"] == 0 and d[2]["current_delay"] == 2 and d[60]["current_delay"] == 3
    assert d[1]["mean_gap"] == 2


def test_parity_reference_sums_to_one():
    p = stats.parity(random_ds("lotofacil", 300))
    assert abs(sum(x["expected_pct"] for x in p["distribution"]) - 1) < 1e-9


def test_pairs_match_bruteforce():
    ds = random_ds("quina", 300, seed=5)
    brute = Counter()
    for row in ds.draws.tolist():
        brute.update(combinations(sorted(row), 2))
    top = stats.top_combinations(ds, 2, 5)["items"]
    for it in top:
        assert brute[tuple(it["numbers"])] == it["count"]
    assert top[0]["count"] == max(brute.values())


def test_trios_match_bruteforce():
    ds = random_ds("lotofacil", 100, seed=2)
    brute = Counter()
    for row in ds.draws.tolist():
        brute.update(combinations(sorted(row), 3))
    top = stats.top_combinations(ds, 3, 3)["items"]
    assert top[0]["count"] == max(brute.values())


def test_sum_theory():
    s = stats.sums(random_ds("megasena", 3000))
    assert abs(s["mean"] - s["expected_mean"]) < 3 * s["expected_std"] / np.sqrt(3000) + 1
    assert s["expected_mean"] == 183.0


def test_repetition_and_consecutive_theory():
    ds = random_ds("lotofacil", 2000)
    r = stats.repetition(ds)
    assert abs(r["mean"] - 9.0) < 0.15
    c = stats.consecutive(random_ds("megasena", 3000))
    assert abs(c["share_with_consecutive"] - c["expected_share_with_consecutive"]) < 0.04


def test_persistence_on_random_data_has_no_signal():
    p = stats.frequency_persistence(random_ds("megasena", 3000, seed=11), 100)
    assert p["n_pairs"] == 29
    assert abs(p["mean_spearman"]) < 0.1


def test_dupla_sena_uses_both_draws():
    ds = random_ds("duplasena", 50)
    assert stats.frequency(ds)["n_draws"] == 100


def test_overview_runs_for_all():
    from app.lotteries.rules import LOTTERIES
    for slug in LOTTERIES:
        ov = stats.overview(random_ds(slug, 120))
        assert ov["meta"]["n_contests"] == 120
