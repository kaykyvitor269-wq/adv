"""Estratégias de geração de jogos.

Princípio matemático: em um sorteio justo TODAS as combinações de mesmo tamanho têm a mesma
probabilidade. Nenhuma estratégia aqui aumenta a chance de um jogo individual. O que elas
controlam é a FORMA da carteira de jogos: perfil (pares/ímpares, faixas, soma), sobreposição
entre jogos e cobertura de dezenas/pares — o que altera a variância e a chance de
"pelo menos um jogo premiado", nunca o valor esperado por real apostado.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations

import numpy as np

from ..analytics.data import DrawSet
from ..analytics.stats import range_bounds
from ..lotteries.rules import LotteryRules

STRATEGIES: dict[str, dict] = {
    "uniforme": {"name": "Aleatória uniforme", "description": "Sorteio uniforme sem qualquer filtro. Linha de base para comparação."},
    "historica": {"name": "Estatística histórica", "description": "Amostragem ponderada pela frequência histórica das dezenas "
                  "(dados anteriores ao concurso-alvo). Reflete o passado; não aumenta a probabilidade."},
    "par_impar": {"name": "Equilíbrio par/ímpar", "description": "Restringe os jogos às proporções par/ímpar mais comuns segundo a distribuição hipergeométrica teórica."},
    "faixas": {"name": "Distribuição por faixas", "description": "Distribui as dezenas proporcionalmente entre as faixas numéricas (estratificação)."},
    "diversificacao": {"name": "Diversificação", "description": "Seleciona jogos minimizando a sobreposição entre eles (busca gulosa sobre candidatos aleatórios)."},
    "cobertura": {"name": "Cobertura combinatória", "description": "Constrói jogos equilibrando o uso de cada dezena e maximizando pares distintos cobertos (aproximação de covering design)."},
    "hibrida": {"name": "Híbrida", "description": "Candidatos com perfil típico (paridade, soma e faixas na região central) + seleção diversificada."},
}


@dataclass
class GenContext:
    rules: LotteryRules
    k: int
    n_games: int
    rng: np.random.Generator
    history: DrawSet | None
    diversification: float = 0.5        # 0 = nenhuma restrição; 1 = máxima
    extras_per_game: int = 0
    notes: list[str] = field(default_factory=list)


def _sample_uniform(ctx: GenContext) -> np.ndarray:
    r = ctx.rules
    return np.sort(ctx.rng.choice(np.arange(r.min_number, r.max_number + 1), size=ctx.k, replace=False))


def _weighted(ctx: GenContext, weights: np.ndarray) -> np.ndarray:
    # Gumbel top-k: amostragem ponderada sem reposição
    g = np.log(weights) - np.log(-np.log(ctx.rng.random(len(weights))))
    idx = np.argpartition(-g, ctx.k)[: ctx.k]
    return np.sort(idx + ctx.rules.min_number)


def _key(game: np.ndarray) -> tuple:
    return tuple(int(x) for x in game)


def _unique_games(ctx: GenContext, sampler, max_tries: int = 200_000) -> list[np.ndarray]:
    seen, out, tries = set(), [], 0
    while len(out) < ctx.n_games and tries < max_tries:
        tries += 1
        g = sampler()
        if g is None:
            continue
        k = _key(g)
        if k not in seen:
            seen.add(k)
            out.append(g)
    if len(out) < ctx.n_games:
        raise ValueError("Não foi possível gerar jogos distintos suficientes com essas restrições.")
    return out


# ------------------------------------------------------------------ perfis
def parity_targets(rules: LotteryRules, k: int, mass: float = 0.7) -> set[int]:
    """Conjunto de contagens de pares que concentra >= `mass` da probabilidade hipergeométrica."""
    from scipy.stats import hypergeom
    evens = sum(1 for x in rules.numbers if x % 2 == 0)
    pmf = {m: hypergeom.pmf(m, rules.universe, evens, k) for m in range(0, k + 1)}
    chosen, acc = set(), 0.0
    for m, p in sorted(pmf.items(), key=lambda kv: -kv[1]):
        chosen.add(m)
        acc += p
        if acc >= mass:
            break
    return chosen


def sum_band(rules: LotteryRules, k: int, z: float = 1.28) -> tuple[float, float]:
    pop = np.array(rules.numbers, dtype=float)
    N = rules.universe
    mu = k * pop.mean()
    sd = np.sqrt(k * pop.var() * (N - k) / max(N - 1, 1))
    return mu - z * sd, mu + z * sd


def typical(rules: LotteryRules, game: np.ndarray, k: int, par: set[int], band: tuple[float, float]) -> bool:
    if int((game % 2 == 0).sum()) not in par:
        return False
    s = float(game.sum())
    if not (band[0] <= s <= band[1]):
        return False
    # nenhuma faixa com mais que o dobro do esperado + 1
    for lo, hi in range_bounds(rules):
        exp = k * (hi - lo + 1) / rules.universe
        if ((game >= lo) & (game <= hi)).sum() > 2 * exp + 1:
            return False
    return True


# ------------------------------------------------------------------ seleção diversificada
def max_overlap_allowed(rules: LotteryRules, k: int, level: float) -> int:
    """Sobreposição máxima tolerada entre dois jogos. level=0 -> k-1 (só proíbe duplicatas);
    level=1 -> próximo do mínimo combinatório (2k - N)."""
    lower = max(0, 2 * k - rules.universe)
    expected = k * k / rules.universe
    floor_target = max(lower, int(np.floor(expected)))
    return int(round((k - 1) - level * ((k - 1) - floor_target)))


def diversified_select(ctx: GenContext, candidate_fn, pool_factor: int = 30) -> list[np.ndarray]:
    r, k = ctx.rules, ctx.k
    limit = max_overlap_allowed(r, k, ctx.diversification)
    pool_size = max(ctx.n_games * pool_factor, 300)
    pool = []
    seen = set()
    tries = 0
    while len(pool) < pool_size and tries < pool_size * 50:
        tries += 1
        g = candidate_fn()
        if g is None:
            continue
        kk = _key(g)
        if kk not in seen:
            seen.add(kk)
            pool.append(g)
    if not pool:
        raise ValueError("Nenhum candidato válido gerado.")
    P = np.zeros((len(pool), r.universe), dtype=np.int16)
    for i, g in enumerate(pool):
        P[i, g - r.min_number] = 1
    chosen: list[int] = []
    usage = np.zeros(r.universe)
    overlap_max = np.zeros(len(pool))
    overlap_sum = np.zeros(len(pool))
    available = np.ones(len(pool), dtype=bool)
    relaxed = False
    for _ in range(ctx.n_games):
        ok = available & (overlap_max <= limit)
        if not ok.any():
            ok = available
            relaxed = True
        if not ok.any():
            break
        # objetivo: menor sobreposição máxima, depois menor soma de sobreposições, depois equilíbrio de uso
        balance = P @ usage
        score = overlap_max * 1e6 + overlap_sum * 1e3 + balance + ctx.rng.random(len(pool)) * 1e-3
        score[~ok] = np.inf
        i = int(np.argmin(score))
        chosen.append(i)
        available[i] = False
        ov = P @ P[i]
        overlap_max = np.maximum(overlap_max, ov)
        overlap_sum += ov
        usage += P[i]
    if relaxed:
        ctx.notes.append(f"Limite de sobreposição ({limit}) não pôde ser respeitado para todos os jogos; "
                         "aplicado o melhor possível dentre os candidatos.")
    if len(chosen) < ctx.n_games:
        raise ValueError("Candidatos insuficientes para a quantidade de jogos pedida.")
    return [pool[i] for i in chosen]


# ------------------------------------------------------------------ estratégias
def gen_uniforme(ctx: GenContext) -> list[np.ndarray]:
    return _unique_games(ctx, lambda: _sample_uniform(ctx))


def historical_weights(ctx: GenContext) -> np.ndarray:
    r = ctx.rules
    if ctx.history is None or len(ctx.history) == 0:
        ctx.notes.append("Sem histórico disponível: pesos uniformes aplicados.")
        return np.ones(r.universe)
    rows = ctx.history.all_draw_rows()
    counts = np.bincount((rows - r.min_number).ravel(), minlength=r.universe).astype(float)
    return counts + 1.0  # suavização de Laplace


def gen_historica(ctx: GenContext) -> list[np.ndarray]:
    w = historical_weights(ctx)
    return _unique_games(ctx, lambda: _weighted(ctx, w))


def gen_par_impar(ctx: GenContext) -> list[np.ndarray]:
    targets = parity_targets(ctx.rules, ctx.k, 0.5)
    r = ctx.rules
    evens = np.array([x for x in r.numbers if x % 2 == 0])
    odds = np.array([x for x in r.numbers if x % 2 == 1])
    tlist = sorted(targets)

    def one():
        e = int(ctx.rng.choice(tlist))
        o = ctx.k - e
        if e > len(evens) or o > len(odds):
            return None
        return np.sort(np.concatenate([ctx.rng.choice(evens, e, replace=False), ctx.rng.choice(odds, o, replace=False)]))
    ctx.notes.append(f"Quantidades de pares permitidas: {tlist} (mais prováveis segundo a hipergeométrica).")
    return _unique_games(ctx, one)


def _stratified(ctx: GenContext) -> np.ndarray:
    r, k = ctx.rules, ctx.k
    bounds = range_bounds(r)
    sizes = np.array([hi - lo + 1 for lo, hi in bounds], dtype=float)
    quota = k * sizes / sizes.sum()
    alloc = np.floor(quota).astype(int)
    rem = k - alloc.sum()
    frac = quota - alloc + ctx.rng.random(len(quota)) * 1e-6
    for i in np.argsort(-frac)[:rem]:
        alloc[i] += 1
    parts = [ctx.rng.choice(np.arange(lo, hi + 1), a, replace=False) for (lo, hi), a in zip(bounds, alloc) if a > 0]
    return np.sort(np.concatenate(parts))


def gen_faixas(ctx: GenContext) -> list[np.ndarray]:
    return _unique_games(ctx, lambda: _stratified(ctx))


def gen_diversificacao(ctx: GenContext) -> list[np.ndarray]:
    return diversified_select(ctx, lambda: _sample_uniform(ctx))


def gen_cobertura(ctx: GenContext) -> list[np.ndarray]:
    r, k = ctx.rules, ctx.k
    N = r.universe
    usage = np.zeros(N)
    pair_cov = np.zeros((N, N), dtype=np.int32)
    games, seen = [], set()
    attempts = 0
    while len(games) < ctx.n_games and attempts < ctx.n_games * 20:
        attempts += 1
        chosen: list[int] = []
        avail = np.ones(N, dtype=bool)
        for _ in range(k):
            new_pairs = (pair_cov[:, chosen] == 0).sum(axis=1) if chosen else np.zeros(N)
            score = usage * 1000 - new_pairs * 10 + ctx.rng.random(N)
            score[~avail] = np.inf
            j = int(np.argmin(score))
            chosen.append(j)
            avail[j] = False
        g = np.sort(np.array(chosen) + r.min_number)
        key = _key(g)
        if key in seen:
            usage += ctx.rng.random(N) * 0.5  # perturba e tenta outra vez
            continue
        seen.add(key)
        games.append(g)
        idx = np.array(chosen)
        usage[idx] += 1
        pair_cov[np.ix_(idx, idx)] += 1
    if len(games) < ctx.n_games:
        raise ValueError("Não foi possível construir jogos de cobertura distintos suficientes.")
    return games


def gen_hibrida(ctx: GenContext) -> list[np.ndarray]:
    par = parity_targets(ctx.rules, ctx.k, 0.8)
    band = sum_band(ctx.rules, ctx.k)

    def cand():
        g = _stratified(ctx) if ctx.rng.random() < 0.5 else _sample_uniform(ctx)
        return g if typical(ctx.rules, g, ctx.k, par, band) else None
    ctx.notes.append(f"Perfil típico: pares ∈ {sorted(par)}, soma entre {band[0]:.0f} e {band[1]:.0f}, "
                     "nenhuma faixa concentrada em excesso. Filtrar perfis NÃO aumenta a probabilidade de cada jogo.")
    return diversified_select(ctx, cand)


GENERATORS = {
    "uniforme": gen_uniforme, "historica": gen_historica, "par_impar": gen_par_impar, "faixas": gen_faixas,
    "diversificacao": gen_diversificacao, "cobertura": gen_cobertura, "hibrida": gen_hibrida,
}


def generate_extras(rules: LotteryRules, n_games: int, per_game: int, rng: np.random.Generator) -> list[list[int] | None]:
    if rules.slug == "maismilionaria":
        t = per_game or rules.extra_bet_min
        if t == 2:
            # Rotaciona os 15 pares de trevos possíveis para diversificar a carteira
            pairs = list(combinations(range(1, 7), 2))
            order = rng.permutation(len(pairs))
            return [list(pairs[order[i % len(pairs)]]) for i in range(n_games)]
        return [sorted(rng.choice(np.arange(1, 7), t, replace=False).tolist()) for _ in range(n_games)]
    if rules.slug == "diadesorte":
        months = rng.permutation(12) + 1
        return [[int(months[i % 12])] for i in range(n_games)]
    return [None] * n_games
