"""Regras oficiais de cada modalidade (módulos independentes, dados declarativos).

Os preços são de referência (reajuste Caixa de julho/2025) e podem ser sobrescritos por
variáveis de ambiente PRICE_<SLUG> (ex.: PRICE_MEGASENA=6.00). Sempre confira a tabela
vigente no portal Loterias Caixa: o sistema exibe a data de referência do preço.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from math import comb

PRICE_REFERENCE = "Tabela Caixa vigente desde 07/2025 (confira no portal oficial)"


@dataclass(frozen=True)
class Tier:
    hits: int          # acertos de dezenas que definem a faixa
    label: str
    faixa: int         # índice da faixa na API oficial (listaRateioPremio.faixa)
    extra: int | None = None   # +Milionária: trevos acertados (None = qualquer)


@dataclass(frozen=True)
class LotteryRules:
    slug: str                     # identificador da API Caixa
    name: str
    min_number: int
    max_number: int
    draw_size: int                # dezenas sorteadas por sorteio
    bet_min: int                  # dezenas mínimas por aposta
    bet_max: int                  # dezenas máximas por aposta
    base_price: float             # preço da aposta simples (bet_min dezenas)
    tiers: tuple[Tier, ...]
    draws_per_contest: int = 1    # Dupla Sena = 2
    grid_cols: int = 10           # layout do volante (distribuição espacial)
    ranges: int = 5               # nº de faixas numéricas para análise
    color: str = "#d4af37"
    # Extras de modalidades específicas
    extra_name: str | None = None          # "Trevos", "Mês da Sorte", "Time do Coração"
    extra_universe: int = 0                # 6 trevos, 12 meses, 80 times
    extra_draw: int = 0                    # 2 trevos sorteados, 1 mês, 1 time
    extra_bet_min: int = 0
    extra_bet_max: int = 0
    extra_tier_faixa: int | None = None    # faixa da premiação exclusiva do extra (mês/time)
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def universe(self) -> int:
        return self.max_number - self.min_number + 1

    @property
    def numbers(self) -> list[int]:
        return list(range(self.min_number, self.max_number + 1))

    @property
    def price(self) -> float:
        env = os.getenv(f"PRICE_{self.slug.upper()}")
        return float(env) if env else self.base_price

    @property
    def total_combinations(self) -> int:
        n = comb(self.universe, self.draw_size)
        if self.slug == "maismilionaria":
            n *= comb(self.extra_universe, self.extra_draw)
        return n

    def simple_bets_in(self, k: int, extras: int = 0) -> int:
        """Quantidade de apostas simples equivalentes a uma aposta com k dezenas."""
        self.validate_bet_size(k, extras)
        n = comb(k, self.bet_min)
        if self.slug == "maismilionaria":
            n *= comb(extras or self.extra_bet_min, self.extra_bet_min)
        return n

    def bet_cost(self, k: int, extras: int = 0) -> float:
        return round(self.simple_bets_in(k, extras) * self.price, 2)

    def validate_bet_size(self, k: int, extras: int = 0) -> None:
        if not (self.bet_min <= k <= self.bet_max):
            raise ValueError(f"{self.name}: aposta deve ter entre {self.bet_min} e {self.bet_max} dezenas (recebido {k}).")
        if self.slug == "maismilionaria":
            e = extras or self.extra_bet_min
            if not (self.extra_bet_min <= e <= self.extra_bet_max):
                raise ValueError(f"+Milionária: escolha entre {self.extra_bet_min} e {self.extra_bet_max} trevos.")

    def validate_numbers(self, nums: list[int], expected: int | None = None) -> list[int]:
        s = sorted(set(int(n) for n in nums))
        if len(s) != len(nums):
            raise ValueError("Dezenas repetidas não são permitidas.")
        if any(n < self.min_number or n > self.max_number for n in s):
            raise ValueError(f"Dezenas devem estar entre {self.min_number} e {self.max_number}.")
        if expected is not None and len(s) != expected:
            raise ValueError(f"Esperado {expected} dezenas, recebido {len(s)}.")
        return s

    def to_dict(self) -> dict:
        return {
            "slug": self.slug, "name": self.name, "min_number": self.min_number, "max_number": self.max_number,
            "universe": self.universe, "draw_size": self.draw_size, "bet_min": self.bet_min, "bet_max": self.bet_max,
            "price": self.price, "price_reference": PRICE_REFERENCE, "draws_per_contest": self.draws_per_contest,
            "grid_cols": self.grid_cols, "ranges": self.ranges, "color": self.color,
            "total_combinations": self.total_combinations,
            "tiers": [{"hits": t.hits, "label": t.label, "faixa": t.faixa, "extra": t.extra} for t in self.tiers],
            "extra": None if not self.extra_name else {
                "name": self.extra_name, "universe": self.extra_universe, "draw": self.extra_draw,
                "bet_min": self.extra_bet_min, "bet_max": self.extra_bet_max,
            },
            "notes": list(self.notes),
        }


def _t(*pairs: tuple[int, str]) -> tuple[Tier, ...]:
    return tuple(Tier(h, lbl, i + 1) for i, (h, lbl) in enumerate(pairs))


LOTTERIES: dict[str, LotteryRules] = {
    "lotofacil": LotteryRules(
        "lotofacil", "Lotofácil", 1, 25, 15, 15, 20, 3.50,
        _t((15, "15 acertos"), (14, "14 acertos"), (13, "13 acertos"), (12, "12 acertos"), (11, "11 acertos")),
        grid_cols=5, ranges=5, color="#a855f7",
    ),
    "megasena": LotteryRules(
        "megasena", "Mega-Sena", 1, 60, 6, 6, 20, 6.00,
        _t((6, "Sena"), (5, "Quina"), (4, "Quadra")), grid_cols=10, ranges=6, color="#22c55e",
    ),
    "quina": LotteryRules(
        "quina", "Quina", 1, 80, 5, 5, 15, 3.00,
        _t((5, "Quina"), (4, "Quadra"), (3, "Terno"), (2, "Duque")), grid_cols=10, ranges=8, color="#3b82f6",
    ),
    "lotomania": LotteryRules(
        "lotomania", "Lotomania", 0, 99, 20, 50, 50, 3.00,
        _t((20, "20 acertos"), (19, "19 acertos"), (18, "18 acertos"), (17, "17 acertos"),
           (16, "16 acertos"), (15, "15 acertos"), (0, "0 acertos")),
        grid_cols=10, ranges=10, color="#f97316",
        notes=("A dezena '00' do volante é representada como 0.",),
    ),
    "duplasena": LotteryRules(
        "duplasena", "Dupla Sena", 1, 50, 6, 6, 15, 3.00,
        _t((6, "Sena 1º sorteio"), (5, "Quina 1º sorteio"), (4, "Quadra 1º sorteio"), (3, "Terno 1º sorteio"),
           (6, "Sena 2º sorteio"), (5, "Quina 2º sorteio"), (4, "Quadra 2º sorteio"), (3, "Terno 2º sorteio")),
        draws_per_contest=2, grid_cols=10, ranges=5, color="#ef4444",
        notes=("Dois sorteios independentes por concurso; a mesma aposta concorre em ambos.",),
    ),
    "diadesorte": LotteryRules(
        "diadesorte", "Dia de Sorte", 1, 31, 7, 7, 15, 2.50,
        _t((7, "7 acertos"), (6, "6 acertos"), (5, "5 acertos"), (4, "4 acertos")),
        grid_cols=7, ranges=4, color="#eab308",
        extra_name="Mês da Sorte", extra_universe=12, extra_draw=1, extra_bet_min=1, extra_bet_max=1,
        extra_tier_faixa=5,
    ),
    "timemania": LotteryRules(
        "timemania", "Timemania", 1, 80, 7, 10, 10, 3.50,
        _t((7, "7 acertos"), (6, "6 acertos"), (5, "5 acertos"), (4, "4 acertos"), (3, "3 acertos")),
        grid_cols=10, ranges=8, color="#10b981",
        extra_name="Time do Coração", extra_universe=80, extra_draw=1, extra_bet_min=1, extra_bet_max=1,
        extra_tier_faixa=6,
        notes=("Aposta com exatamente 10 dezenas; 7 são sorteadas.",),
    ),
    "maismilionaria": LotteryRules(
        "maismilionaria", "+Milionária", 1, 50, 6, 6, 12, 6.00,
        (
            Tier(6, "6 acertos + 2 trevos", 1, 2), Tier(6, "6 acertos + 1 ou 0 trevo", 2, -1),
            Tier(5, "5 acertos + 2 trevos", 3, 2), Tier(5, "5 acertos + 1 ou 0 trevo", 4, -1),
            Tier(4, "4 acertos + 2 trevos", 5, 2), Tier(4, "4 acertos + 1 ou 0 trevo", 6, -1),
            Tier(3, "3 acertos + 2 trevos", 7, 2), Tier(3, "3 acertos + 1 trevo", 8, 1),
            Tier(2, "2 acertos + 2 trevos", 9, 2), Tier(2, "2 acertos + 1 trevo", 10, 1),
        ),
        grid_cols=10, ranges=5, color="#0ea5e9",
        extra_name="Trevos", extra_universe=6, extra_draw=2, extra_bet_min=2, extra_bet_max=6,
        notes=("Custo = C(dezenas,6) × C(trevos,2) × preço. Confira no portal as combinações dezenas/trevos aceitas.",),
    ),
}


def get_rules(slug: str) -> LotteryRules:
    try:
        return LOTTERIES[slug]
    except KeyError:
        raise ValueError(f"Modalidade desconhecida: {slug}. Opções: {', '.join(LOTTERIES)}") from None
