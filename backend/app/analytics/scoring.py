"""Apuração exata de apostas (simples ou múltiplas) contra um resultado.

Uma aposta múltipla com k dezenas equivale a todas as C(k, d) apostas simples contidas nela e
recebe por cada uma delas. Com m acertos, o nº de apostas simples com exatamente h acertos é
C(m,h)·C(k-m, d-h). Esta função devolve {faixa_oficial: quantidade_de_apostas_simples_premiadas}.
"""
from __future__ import annotations

from math import comb

import numpy as np

from ..lotteries.rules import LotteryRules


def _single_draw_counts(rules: LotteryRules, k: int, m: int, faixa_offset: int = 0) -> dict[int, int]:
    out: dict[int, int] = {}
    tiers = rules.tiers[: len(rules.tiers) // rules.draws_per_contest] if rules.draws_per_contest == 2 else rules.tiers
    if rules.bet_min == rules.bet_max:          # Lotomania, Timemania: uma única aposta simples
        for t in tiers:
            if t.hits == m:
                out[t.faixa + faixa_offset] = 1
        return out
    d = rules.bet_min
    for t in tiers:
        c = comb(m, t.hits) * comb(k - m, d - t.hits) if t.hits <= m and d - t.hits <= k - m else 0
        if c:
            out[t.faixa + faixa_offset] = c
    return out


def _mais_tier(rules: LotteryRules, h: int, j: int) -> int | None:
    for t in rules.tiers:
        if t.hits != h:
            continue
        if t.extra == j or (t.extra == -1 and j in (0, 1)):
            return t.faixa
    return None


def prize_counts(rules: LotteryRules, game: np.ndarray | list[int], draw: np.ndarray | list[int],
                 second: np.ndarray | list[int] | None = None, game_extras: list[int] | None = None,
                 draw_extras: list[int] | None = None) -> tuple[dict[int, int], int]:
    """Retorna (contagem por faixa, acertos máximos de dezenas)."""
    g = set(int(x) for x in game)
    k = len(g)
    m = len(g & set(int(x) for x in draw))
    if rules.slug == "maismilionaria":
        t = len(game_extras or [])
        tm = len(set(game_extras or []) & set(draw_extras or [])) if draw_extras else 0
        out: dict[int, int] = {}
        if t < 2:
            return out, m
        for h in range(0, min(m, 6) + 1):
            nh = comb(m, h) * comb(k - m, 6 - h) if 6 - h <= k - m else 0
            if not nh:
                continue
            for j in range(0, 3):
                nj = comb(tm, j) * comb(t - tm, 2 - j) if 2 - j <= t - tm and j <= tm else 0
                f = _mais_tier(rules, h, j)
                if nj and f is not None:
                    out[f] = out.get(f, 0) + nh * nj
        return out, m
    out = _single_draw_counts(rules, k, m)
    best = m
    if rules.draws_per_contest == 2 and second is not None:
        m2 = len(g & set(int(x) for x in second))
        for f, c in _single_draw_counts(rules, k, m2, faixa_offset=len(rules.tiers) // 2).items():
            out[f] = out.get(f, 0) + c
        best = max(best, m2)
    if rules.slug == "diadesorte" and game_extras and draw_extras and rules.extra_tier_faixa:
        if int(game_extras[0]) == int(draw_extras[0]):
            out[rules.extra_tier_faixa] = 1
    return out, best


def payout(counts: dict[int, int], prize_values: dict[int, float]) -> tuple[float, bool]:
    """Valor recebido com o rateio OFICIAL do concurso. Retorna (valor, faixa_sem_valor_conhecido)."""
    total, unknown = 0.0, False
    for f, c in counts.items():
        v = prize_values.get(f)
        if v is None or v == 0:
            unknown = True   # ex.: faixa principal acumulada — valor que seria pago não é observável
        else:
            total += c * v
    return total, unknown


def min_prize_hits(rules: LotteryRules) -> set[int]:
    return {t.hits for t in rules.tiers}
