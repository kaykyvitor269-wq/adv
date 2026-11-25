from app.analytics.scoring import payout, prize_counts
from app.lotteries.rules import get_rules


def test_mega_multiple_bet_counts():
    r = get_rules("megasena")
    counts, m = prize_counts(r, [1, 2, 3, 4, 5, 6, 7], [1, 2, 3, 4, 5, 6])
    assert m == 6
    assert counts == {1: 1, 2: 6}            # 1 sena + 6 quinas (C(6,5)*C(1,1))


def test_mega_quadra_with_8_numbers():
    counts, _ = prize_counts(get_rules("megasena"), [1, 2, 3, 4, 10, 11, 12, 13], [1, 2, 3, 4, 50, 51])
    assert counts == {3: 6}                  # C(4,4)*C(4,2) = 6 quadras


def test_lotomania_zero_hits_prize():
    r = get_rules("lotomania")
    game = list(range(50, 100))
    draw = list(range(0, 20))
    counts, m = prize_counts(r, game, draw)
    assert m == 0 and counts == {7: 1}


def test_dupla_sena_second_draw():
    r = get_rules("duplasena")
    counts, best = prize_counts(r, [1, 2, 3, 4, 5, 6], [40, 41, 42, 43, 44, 45], second=[1, 2, 3, 4, 5, 6])
    assert best == 6 and counts == {5: 1}


def test_mais_milionaria_tiers():
    r = get_rules("maismilionaria")
    c, _ = prize_counts(r, [1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6], game_extras=[1, 2], draw_extras=[1, 2])
    assert c == {1: 1}
    c, _ = prize_counts(r, [1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6], game_extras=[1, 2], draw_extras=[3, 4])
    assert c == {2: 1}
    c, _ = prize_counts(r, [1, 2, 3, 10, 11, 12], [1, 2, 3, 4, 5, 6], game_extras=[1, 2], draw_extras=[2, 5])
    assert c == {8: 1}
    c, _ = prize_counts(r, [1, 2, 3, 10, 11, 12], [1, 2, 3, 4, 5, 6], game_extras=[1, 2], draw_extras=[4, 5])
    assert c == {}


def test_payout_flags_unvalued_jackpot():
    v, unk = payout({1: 1, 2: 6}, {1: 0.0, 2: 1000.0})
    assert v == 6000.0 and unk
