"""Motor estatístico descritivo + testes de hipótese.

Cada métrica é acompanhada do valor TEÓRICO esperado num sorteio justo, para que o usuário
veja quando um desvio é compatível com o acaso. Frequência e atraso descrevem o PASSADO;
num sorteio sem reposição e justo eles não alteram a probabilidade do próximo concurso.
"""
from __future__ import annotations

from itertools import combinations
from math import comb

import numpy as np
from scipy import stats as sps

from .data import DrawSet

DISCLAIMER = ("Estatísticas descritivas do histórico oficial. Em sorteios justos e independentes, frequências "
              "e atrasos passados não tornam nenhuma dezena mais provável no próximo concurso.")


def _rows(ds: DrawSet, both_draws: bool = True) -> np.ndarray:
    return ds.all_draw_rows() if both_draws else ds.draws


def _meta(ds: DrawSet) -> dict:
    return {"lottery": ds.rules.slug, "n_contests": len(ds),
            "first_contest": int(ds.contests[0]) if len(ds) else None,
            "last_contest": ds.last_contest}


# ------------------------------------------------------------------ frequência
def frequency(ds: DrawSet) -> dict:
    r = ds.rules
    rows = _rows(ds)
    counts = np.bincount((rows - r.min_number).ravel(), minlength=r.universe) if len(rows) else np.zeros(r.universe, int)
    n_draws = len(rows)
    expected = n_draws * r.draw_size / r.universe
    chi2 = p = None
    if n_draws >= 5 and expected >= 5:
        # Correção: num sorteio sem reposição as contagens não são multinomiais exatas, mas o qui-quadrado
        # com fator (N-1)/(N-d) é a aproximação padrão para loterias.
        raw = float(((counts - expected) ** 2 / expected).sum())
        factor = (r.universe - 1) / (r.universe - r.draw_size)
        chi2 = raw * factor
        p = float(sps.chi2.sf(chi2, r.universe - 1))
    order = np.argsort(-counts, kind="stable")
    items = [{"number": int(i + r.min_number), "count": int(counts[i]),
              "pct": float(counts[i] / n_draws) if n_draws else 0.0,
              "deviation": float((counts[i] - expected) / expected) if expected else 0.0} for i in range(r.universe)]
    return {
        **_meta(ds), "n_draws": n_draws, "expected_per_number": expected,
        "items": items,
        "most": [items[i] for i in order[:10]],
        "least": [items[i] for i in order[::-1][:10]],
        "chi2": chi2, "chi2_df": r.universe - 1, "p_value": p,
        "interpretation": _chi_text(p),
        "disclaimer": DISCLAIMER,
    }


def _chi_text(p: float | None) -> str:
    if p is None:
        return "Amostra insuficiente para teste de uniformidade."
    if p < 0.01:
        return (f"p = {p:.4f}: desvio da uniformidade estatisticamente significativo (1%). Isso descreve o passado "
                "(pode refletir variação amostral, mudanças de equipamento/procedimento ou múltiplas janelas testadas) "
                "e NÃO implica previsibilidade — veja o teste de persistência preditiva.")
    return (f"p = {p:.4f}: as frequências são compatíveis com um sorteio uniforme — as diferenças entre dezenas "
            "mais e menos sorteadas são explicáveis pelo acaso.")


def frequency_windows(ds: DrawSet, windows=(10, 20, 50, 100, 200)) -> dict:
    out = {"all": frequency(ds)}
    for w in windows:
        if len(ds) >= 1:
            out[str(w)] = frequency(ds.last(w))
    return out


def frequency_persistence(ds: DrawSet, window: int = 100) -> dict:
    """Teste de CAPACIDADE PREDITIVA: a frequência numa janela prevê a frequência na janela seguinte?

    Divide o histórico em blocos consecutivos e não sobrepostos de `window` concursos e calcula a
    correlação de Spearman entre as contagens de cada bloco e do bloco seguinte. Se frequências
    passadas tivessem valor preditivo, a correlação média seria positiva e significativa.
    """
    r = ds.rules
    n_blocks = len(ds) // window
    if n_blocks < 3:
        return {**_meta(ds), "window": window, "n_pairs": 0, "mean_spearman": None, "p_value": None,
                "interpretation": "Histórico insuficiente para o teste de persistência."}
    start = len(ds) - n_blocks * window
    counts = []
    for b in range(n_blocks):
        part = ds.slice(start + b * window, start + (b + 1) * window)
        rows = part.all_draw_rows()
        counts.append(np.bincount((rows - r.min_number).ravel(), minlength=r.universe))
    rhos = np.array([sps.spearmanr(counts[i], counts[i + 1]).statistic for i in range(n_blocks - 1)])
    rhos = rhos[~np.isnan(rhos)]
    t = sps.ttest_1samp(rhos, 0.0, alternative="greater") if len(rhos) > 1 else None
    p = float(t.pvalue) if t is not None else None
    mean = float(rhos.mean()) if len(rhos) else None
    if p is None:
        txt = "Amostra insuficiente."
    elif p < 0.05:
        txt = (f"Correlação média {mean:.3f} (p={p:.4f}): há persistência estatisticamente detectável entre janelas "
               f"de {window} concursos, porém {'pequena' if mean < 0.2 else 'moderada'} (ρ² ≈ {mean*mean:.3f}). Pode refletir um "
               "viés antigo do histórico (compare com a uniformidade nos últimos concursos). Só teria uso prático se "
               "confirmada no backtesting fora da amostra.")
    else:
        txt = (f"Correlação média {mean:.3f} (p={p:.3f}): a frequência de uma janela NÃO prevê a da janela seguinte. "
               "Dezenas 'quentes' ou 'frias' não mantêm o comportamento — sem capacidade preditiva.")
    return {**_meta(ds), "window": window, "n_pairs": int(len(rhos)), "mean_spearman": mean,
            "rhos": [float(x) for x in rhos], "p_value": p, "interpretation": txt}


# ------------------------------------------------------------------ atrasos / intervalos
def delays(ds: DrawSet) -> dict:
    r = ds.rules
    ind = ds.indicator(_rows(ds))
    n = len(ind)
    p = r.draw_size / r.universe
    out = []
    for j in range(r.universe):
        pos = np.flatnonzero(ind[:, j])
        current = int(n - 1 - pos[-1]) if len(pos) else n
        gaps = np.diff(pos) if len(pos) > 1 else np.array([])
        out.append({
            "number": j + r.min_number, "current_delay": current,
            "mean_gap": float(gaps.mean()) if len(gaps) else None,
            "max_gap": int(gaps.max()) if len(gaps) else None,
            "appearances": int(len(pos)),
            # P(atraso >= atual) num processo geométrico — mede quão incomum é, NÃO a chance de sair agora
            "p_delay_at_least": float((1 - p) ** current),
        })
    out.sort(key=lambda x: -x["current_delay"])
    return {**_meta(ds), "unit": "sorteios", "expected_gap": 1 / p, "items": out,
            "note": "Atraso atual em nº de sorteios. A chance da dezena sair no próximo sorteio continua "
                    f"{r.draw_size}/{r.universe} = {p:.4f}, independentemente do atraso.",
            "disclaimer": DISCLAIMER}


# ------------------------------------------------------------------ distribuições com referência teórica
def _hypergeom_ref(N: int, K: int, d: int) -> dict[int, float]:
    """Distribuição de quantas de K dezenas 'marcadas' aparecem entre d sorteadas."""
    return {m: float(sps.hypergeom.pmf(m, N, K, d)) for m in range(0, min(K, d) + 1)}


def _dist(values: np.ndarray, ref: dict[int, float]) -> list[dict]:
    n = len(values)
    c = np.bincount(values, minlength=max(ref) + 1) if n else np.zeros(max(ref) + 1, int)
    return [{"value": k, "observed": int(c[k]) if k < len(c) else 0,
             "observed_pct": float(c[k] / n) if n and k < len(c) else 0.0, "expected_pct": ref[k]} for k in sorted(ref)]


def _gof(values: np.ndarray, ref: dict[int, float]) -> float | None:
    n = len(values)
    if n < 30:
        return None
    keys = sorted(ref)
    obs = np.bincount(values, minlength=max(keys) + 1)[keys].astype(float)
    exp = np.array([ref[k] for k in keys]) * n
    # agrupa caudas com esperado < 5
    o2, e2, acc_o, acc_e = [], [], 0.0, 0.0
    for o, e in zip(obs, exp):
        acc_o += o
        acc_e += e
        if acc_e >= 5:
            o2.append(acc_o)
            e2.append(acc_e)
            acc_o = acc_e = 0.0
    if acc_e > 0 and e2:
        o2[-1] += acc_o
        e2[-1] += acc_e
    if len(e2) < 2:
        return None
    return float(sps.chisquare(o2, np.array(e2) * sum(o2) / sum(e2)).pvalue)


def parity(ds: DrawSet) -> dict:
    r = ds.rules
    rows = _rows(ds)
    evens_universe = sum(1 for x in r.numbers if x % 2 == 0)
    ev = (rows % 2 == 0).sum(axis=1) if len(rows) else np.array([], int)
    ref = _hypergeom_ref(r.universe, evens_universe, r.draw_size)
    return {**_meta(ds), "evens_in_universe": evens_universe,
            "distribution": [{**x, "label": f"{x['value']}P/{r.draw_size - x['value']}I"} for x in _dist(ev, ref)],
            "p_value": _gof(ev, ref), "mean_evens": float(ev.mean()) if len(ev) else None,
            "expected_mean_evens": r.draw_size * evens_universe / r.universe}


def range_bounds(rules) -> list[tuple[int, int]]:
    size = int(np.ceil(rules.universe / rules.ranges))
    out, lo = [], rules.min_number
    while lo <= rules.max_number:
        hi = min(lo + size - 1, rules.max_number)
        out.append((lo, hi))
        lo = hi + 1
    return out


def ranges(ds: DrawSet) -> dict:
    r = ds.rules
    rows = _rows(ds)
    bounds = range_bounds(r)
    per = []
    for lo, hi in bounds:
        cnt = ((rows >= lo) & (rows <= hi)).sum(axis=1) if len(rows) else np.array([], int)
        K = hi - lo + 1
        per.append({"range": f"{lo:02d}-{hi:02d}", "lo": lo, "hi": hi, "mean": float(cnt.mean()) if len(cnt) else None,
                    "expected_mean": r.draw_size * K / r.universe,
                    "total": int(cnt.sum()) if len(cnt) else 0,
                    "distribution": _dist(cnt, _hypergeom_ref(r.universe, K, r.draw_size))})
    # padrão de distribuição mais comum (ex.: "2-1-1-2-0-0")
    patterns: dict[str, int] = {}
    if len(rows):
        mat = np.stack([((rows >= lo) & (rows <= hi)).sum(axis=1) for lo, hi in bounds], axis=1)
        keys, counts = np.unique(mat, axis=0, return_counts=True)
        order = np.argsort(-counts)[:10]
        patterns = {"-".join(map(str, keys[i])): int(counts[i]) for i in order}
    return {**_meta(ds), "ranges": per, "top_patterns": patterns, "n_draws": len(rows)}


def sums(ds: DrawSet) -> dict:
    r = ds.rules
    rows = _rows(ds)
    s = rows.sum(axis=1).astype(int) if len(rows) else np.array([], int)
    N, d = r.universe, r.draw_size
    pop = np.array(r.numbers, dtype=float)
    mu = d * pop.mean()
    var = d * pop.var() * (N - d) / (N - 1)   # amostragem sem reposição
    hist = []
    if len(s):
        bins = np.linspace(s.min(), s.max() + 1, 21)
        h, e = np.histogram(s, bins=bins)
        hist = [{"from": int(e[i]), "to": int(e[i + 1]), "count": int(h[i])} for i in range(len(h))]
    return {**_meta(ds), "mean": float(s.mean()) if len(s) else None, "std": float(s.std()) if len(s) else None,
            "expected_mean": mu, "expected_std": float(np.sqrt(var)),
            "p10": float(np.percentile(s, 10)) if len(s) else None,
            "p90": float(np.percentile(s, 90)) if len(s) else None,
            "min": int(s.min()) if len(s) else None, "max": int(s.max()) if len(s) else None, "histogram": hist}


def repetition(ds: DrawSet) -> dict:
    """Quantas dezenas se repetem do concurso anterior (1º sorteio)."""
    r = ds.rules
    ind = ds.indicator(ds.draws)
    rep = (ind[1:] & ind[:-1]).sum(axis=1) if len(ind) > 1 else np.array([], int)
    ref = _hypergeom_ref(r.universe, r.draw_size, r.draw_size)
    return {**_meta(ds), "distribution": _dist(rep, ref), "mean": float(rep.mean()) if len(rep) else None,
            "expected_mean": r.draw_size ** 2 / r.universe, "p_value": _gof(rep, ref),
            "last": int(rep[-1]) if len(rep) else None}


def consecutive(ds: DrawSet) -> dict:
    rows = np.sort(_rows(ds), axis=1)
    if not len(rows):
        return {**_meta(ds), "distribution": [], "share_with_consecutive": None}
    diffs = np.diff(rows, axis=1) == 1
    pairs = diffs.sum(axis=1)
    longest = np.ones(len(rows), dtype=int)
    run = np.ones(len(rows), dtype=int)
    for j in range(diffs.shape[1]):
        run = np.where(diffs[:, j], run + 1, 1)
        longest = np.maximum(longest, run)
    vals, cnt = np.unique(longest, return_counts=True)
    r = ds.rules
    # P(sem consecutivos) exata: C(N-d+1, d)/C(N, d)
    p_none = comb(r.universe - r.draw_size + 1, r.draw_size) / comb(r.universe, r.draw_size)
    return {**_meta(ds), "mean_consecutive_pairs": float(pairs.mean()),
            "share_with_consecutive": float((pairs > 0).mean()), "expected_share_with_consecutive": 1 - p_none,
            "longest_run_distribution": [{"length": int(v), "count": int(c), "pct": float(c / len(rows))}
                                         for v, c in zip(vals, cnt)]}


def spatial(ds: DrawSet) -> dict:
    """Distribuição no volante (linhas x colunas)."""
    r = ds.rules
    rows = _rows(ds)
    idx = (rows - r.min_number).ravel()
    cols = r.grid_cols
    n_rows = int(np.ceil(r.universe / cols))
    grid = np.zeros((n_rows, cols), dtype=int)
    if len(idx):
        np.add.at(grid, (idx // cols, idx % cols), 1)
    cells = [[{"number": rr * cols + cc + r.min_number, "count": int(grid[rr, cc])}
              for cc in range(cols) if rr * cols + cc < r.universe] for rr in range(n_rows)]
    return {**_meta(ds), "grid": cells, "row_totals": grid.sum(axis=1).tolist(), "col_totals": grid.sum(axis=0).tolist(),
            "expected_row_total": len(rows) * r.draw_size * cols / r.universe}


# ------------------------------------------------------------------ combinatória
def _combo_counts(rows: np.ndarray, size: int, universe: int, offset: int) -> tuple[np.ndarray, np.ndarray]:
    idx = rows.astype(np.int64) - offset
    combs = np.array(list(combinations(range(rows.shape[1]), size)), dtype=np.int64)
    codes = np.zeros((len(rows), len(combs)), dtype=np.int64)
    for k in range(size):
        codes = codes * universe + idx[:, combs[:, k]]
    uniq, cnt = np.unique(codes.ravel(), return_counts=True)
    return uniq, cnt


def top_combinations(ds: DrawSet, size: int = 2, top: int = 20) -> dict:
    r = ds.rules
    rows = np.sort(_rows(ds), axis=1)
    if size not in (2, 3, 4):
        raise ValueError("Tamanho de combinação deve ser 2, 3 ou 4.")
    if not len(rows):
        return {**_meta(ds), "size": size, "items": []}
    uniq, cnt = _combo_counts(rows, size, r.universe, r.min_number)
    order = np.argsort(-cnt, kind="stable")[:top]
    items = []
    for i in order:
        code, nums = int(uniq[i]), []
        for _ in range(size):
            nums.append(code % r.universe + r.min_number)
            code //= r.universe
        items.append({"numbers": sorted(nums), "count": int(cnt[i])})
    # esperado por combinação: n * C(N-size, d-size)/C(N, d)
    exp = len(rows) * comb(r.universe - size, r.draw_size - size) / comb(r.universe, r.draw_size)
    return {**_meta(ds), "size": size, "expected_per_combination": exp, "items": items,
            "distinct_observed": int(len(uniq)), "possible": comb(r.universe, size),
            "note": "Com muitas combinações possíveis, algumas aparecerão bem acima da média por puro acaso "
                    "(problema das comparações múltiplas)."}


def intersection(ds: DrawSet, a: int, b: int) -> dict:
    pos = {int(c): i for i, c in enumerate(ds.contests)}
    if a not in pos or b not in pos:
        raise ValueError("Concurso não encontrado na base.")
    sa, sb = set(ds.draws[pos[a]].tolist()), set(ds.draws[pos[b]].tolist())
    r = ds.rules
    common = sorted(sa & sb)
    return {"lottery": r.slug, "a": a, "b": b, "numbers_a": sorted(sa), "numbers_b": sorted(sb), "common": common,
            "n_common": len(common), "expected_common": r.draw_size ** 2 / r.universe}


def overview(ds: DrawSet) -> dict:
    return {
        "meta": _meta(ds),
        "frequency": frequency(ds),
        "frequency_last_100": frequency(ds.last(100)),
        "persistence": frequency_persistence(ds, 100 if len(ds) >= 400 else max(10, len(ds) // 4)),
        "delays": delays(ds),
        "parity": parity(ds),
        "ranges": ranges(ds),
        "sums": sums(ds),
        "repetition": repetition(ds),
        "consecutive": consecutive(ds),
        "spatial": spatial(ds),
        "pairs": top_combinations(ds, 2, 15),
        "disclaimer": DISCLAIMER,
    }
