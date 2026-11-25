"""Carregamento dos concursos oficiais em matrizes NumPy (somente leitura)."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import date

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..lotteries.rules import LotteryRules, get_rules
from ..models import Contest


@dataclass(frozen=True)
class DrawSet:
    rules: LotteryRules
    contests: np.ndarray          # nº do concurso de cada linha (ordem cronológica)
    dates: list[date | None]
    draws: np.ndarray             # (n, draw_size) dezenas ordenadas (1º sorteio)
    second: np.ndarray | None     # (n, draw_size) Dupla Sena 2º sorteio
    extras: list[list[str] | None]
    prizes: list[dict[int, float]]  # faixa -> valor pago por ganhador (rateio oficial)

    def __len__(self) -> int:
        return len(self.contests)

    @property
    def last_contest(self) -> int | None:
        return int(self.contests[-1]) if len(self.contests) else None

    def all_draw_rows(self) -> np.ndarray:
        """Todos os sorteios como linhas (Dupla Sena: 2 sorteios independentes por concurso)."""
        if self.second is None or len(self.second) == 0:
            return self.draws
        out = np.empty((len(self.draws) * 2, self.draws.shape[1]), dtype=self.draws.dtype)
        out[0::2], out[1::2] = self.draws, self.second
        return out

    def indicator(self, rows: np.ndarray | None = None) -> np.ndarray:
        """Matriz booleana (n, universo)."""
        rows = self.draws if rows is None else rows
        m = np.zeros((len(rows), self.rules.universe), dtype=bool)
        if len(rows):
            m[np.arange(len(rows))[:, None], rows - self.rules.min_number] = True
        return m

    def slice(self, start: int = 0, stop: int | None = None) -> "DrawSet":
        sl = slice(start, stop)
        return DrawSet(self.rules, self.contests[sl], self.dates[sl], self.draws[sl],
                       None if self.second is None else self.second[sl], self.extras[sl], self.prizes[sl])

    def until(self, contest_number: int) -> "DrawSet":
        """Somente concursos estritamente ANTERIORES a contest_number (sem vazamento de futuro)."""
        idx = int(np.searchsorted(self.contests, contest_number, side="left"))
        return self.slice(0, idx)

    def last(self, n: int | None) -> "DrawSet":
        return self if not n else self.slice(max(0, len(self) - n))


_cache: dict[str, tuple[tuple, DrawSet]] = {}
_lock = threading.Lock()


def load_drawset(s: Session, slug: str, with_prizes: bool = True) -> DrawSet:
    rules = get_rules(slug)
    sig = tuple(s.execute(select(func.count(), func.max(Contest.number), func.max(Contest.updated_at))
                          .where(Contest.lottery == slug)).one())
    with _lock:
        hit = _cache.get(slug)
        if hit and hit[0] == sig:
            return hit[1]
    rows = s.scalars(select(Contest).where(Contest.lottery == slug).order_by(Contest.number)).all()
    d = rules.draw_size
    draws = np.array([r.numbers for r in rows], dtype=np.int16).reshape(-1, d)
    second = None
    if rules.draws_per_contest == 2:
        second = np.array([r.numbers_second for r in rows], dtype=np.int16).reshape(-1, d)
    prizes = [{p.faixa: p.prize_value for p in r.prizes} for r in rows] if with_prizes else [{} for _ in rows]
    ds = DrawSet(rules, np.array([r.number for r in rows], dtype=np.int64), [r.draw_date for r in rows],
                 draws, second, [r.extras for r in rows], prizes)
    with _lock:
        _cache[slug] = (sig, ds)
    return ds


def drawset_from_arrays(slug: str, draws: list[list[int]], second: list[list[int]] | None = None,
                        start_number: int = 1) -> DrawSet:
    """Usado em testes e simulações: monta um DrawSet a partir de listas (dados NÃO oficiais)."""
    rules = get_rules(slug)
    n = len(draws)
    return DrawSet(rules, np.arange(start_number, start_number + n), [None] * n,
                   np.array([sorted(x) for x in draws], dtype=np.int16).reshape(-1, rules.draw_size),
                   None if second is None else np.array([sorted(x) for x in second], dtype=np.int16),
                   [None] * n, [{} for _ in range(n)])
