"""Probabilidades EXATAS via distribuição hipergeométrica (aritmética inteira, sem aproximação).

Para uma aposta com k dezenas num universo N com d sorteadas, o nº de acertos m segue
Hipergeométrica(N, d, k):  P(m) = C(d,m)·C(N-d,k-m) / C(N,k).
A faixa premiada da aposta múltipla é a do melhor jogo simples contido nela, que tem
exatamente m acertos (m <= d). Por isso a probabilidade de "atingir a faixa h" é P(m = h).
"""
from __future__ import annotations

from fractions import Fraction
from math import comb

from ..lotteries.rules import LotteryRules


def hypergeom_pmf(N: int, d: int, k: int, m: int) -> Fraction:
    if m < 0 or m > min(d, k) or k - m > N - d:
        return Fraction(0)
    return Fraction(comb(d, m) * comb(N - d, k - m), comb(N, k))


def hits_distribution(rules: LotteryRules, k: int) -> dict[int, Fraction]:
    return {m: hypergeom_pmf(rules.universe, rules.draw_size, k, m) for m in range(0, min(k, rules.draw_size) + 1)}


def trevo_distribution(t: int) -> dict[int, Fraction]:
    return {j: hypergeom_pmf(6, 2, t, j) for j in range(0, 3)}


def winning_simple_bets(k: int, d_bet: int, m: int, h: int) -> int:
    """Numa aposta com k dezenas e m acertos, quantos jogos simples (d_bet dezenas) têm exatamente h acertos."""
    return comb(m, h) * comb(k - m, d_bet - h)


def _odds(p: Fraction) -> float | None:
    return None if p == 0 else float(1 / p)


def tier_probabilities(rules: LotteryRules, k: int, extras: int = 0) -> dict:
    rules.validate_bet_size(k, extras)
    dist = hits_distribution(rules, k)
    tiers = []
    if rules.slug == "maismilionaria":
        t = extras or rules.extra_bet_min
        tdist = trevo_distribution(t)
        for tier in rules.tiers:
            ph = dist.get(tier.hits, Fraction(0))
            if tier.extra == 2:
                pt = tdist[2]
            elif tier.extra == 1:
                pt = tdist[1]
            else:  # 1 ou nenhum trevo
                pt = tdist[0] + tdist[1]
            p = ph * pt
            tiers.append({"label": tier.label, "hits": tier.hits, "probability": float(p), "odds_1_in": _odds(p),
                          "exact": f"{p.numerator}/{p.denominator}"})
        p_any = sum((Fraction(t["exact"]) for t in tiers), Fraction(0))
    else:
        seen = set()
        for tier in rules.tiers:
            if tier.hits in seen:   # Dupla Sena repete faixas por sorteio
                continue
            seen.add(tier.hits)
            p = dist.get(tier.hits, Fraction(0))
            if rules.draws_per_contest == 2:
                label = tier.label.replace(" 1º sorteio", "") + " (por sorteio)"
            else:
                label = tier.label
            tiers.append({"label": label, "hits": tier.hits, "probability": float(p), "odds_1_in": _odds(p),
                          "exact": f"{p.numerator}/{p.denominator}"})
        p_one = sum((dist.get(h, Fraction(0)) for h in seen), Fraction(0))
        p_any = 1 - (1 - p_one) ** rules.draws_per_contest
        if rules.extra_name and rules.extra_tier_faixa:
            pe = Fraction(1, rules.extra_universe)
            tiers.append({"label": rules.extra_name + " (prêmio independente)", "hits": None, "probability": float(pe),
                          "odds_1_in": float(1 / pe), "exact": f"1/{rules.extra_universe}"})
    expected_hits = Fraction(k * rules.draw_size, rules.universe)
    return {
        "lottery": rules.slug, "numbers_per_bet": k, "extras_per_bet": extras or rules.extra_bet_min or None,
        "simple_bets": rules.simple_bets_in(k, extras), "cost": rules.bet_cost(k, extras),
        "tiers": tiers,
        "p_any_prize": float(p_any), "p_any_prize_odds_1_in": _odds(p_any),
        "p_any_prize_note": "Probabilidade de pelo menos uma faixa de dezenas por concurso"
                            + (" (dois sorteios independentes)" if rules.draws_per_contest == 2 else "")
                            + ("; prêmio do extra não incluído" if rules.extra_tier_faixa else ""),
        "expected_hits": float(expected_hits),
        "hits_distribution": {str(m): float(p) for m, p in dist.items()},
    }
