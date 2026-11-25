"""Cliente da API pública do Portal Loterias Caixa.

Endpoints:  {base}/{modalidade}/            -> último concurso
            {base}/{modalidade}/{numero}    -> concurso específico
Resiliência: timeout, retentativas com backoff exponencial + jitter, e circuit breaker simples.
Nunca inventa dados: qualquer falha vira exceção CaixaUnavailable e é registrada pelo importador.
"""
from __future__ import annotations

import logging
import random
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import httpx

from ..core.config import settings
from ..lotteries.rules import LotteryRules

log = logging.getLogger("lotomind.collector")

MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
          "setembro", "outubro", "novembro", "dezembro"]


class CaixaUnavailable(Exception):
    def __init__(self, kind: str, detail: str, status: int | None = None):
        super().__init__(detail)
        self.kind, self.detail, self.status = kind, detail, status


class ContestNotFound(CaixaUnavailable):
    pass


@dataclass
class ParsedContest:
    lottery: str
    number: int
    draw_date: date | None
    numbers: list[int]
    numbers_draw_order: list[int] | None
    numbers_second: list[int] | None
    extras: list[str] | None
    accumulated: bool | None
    total_collected: float | None
    next_estimate: float | None
    location: str | None
    prizes: list[dict]
    prizes_complete: bool
    latest_flag: bool


class CircuitBreaker:
    def __init__(self, threshold: int = 8, cooldown: float = 60.0):
        self.threshold, self.cooldown = threshold, cooldown
        self.failures = 0
        self.opened_at: float | None = None
        self._lock = threading.Lock()

    def check(self) -> None:
        with self._lock:
            if self.opened_at and time.monotonic() - self.opened_at < self.cooldown:
                raise CaixaUnavailable("circuit_open", "Fonte oficial instável: coleta pausada temporariamente.")
            if self.opened_at:
                self.opened_at, self.failures = None, 0

    def record(self, ok: bool) -> None:
        with self._lock:
            if ok:
                self.failures = 0
            else:
                self.failures += 1
                if self.failures >= self.threshold:
                    self.opened_at = time.monotonic()


class CaixaClient:
    def __init__(self, base_url: str | None = None, transport: httpx.BaseTransport | None = None,
                 max_retries: int | None = None, backoff_base: float = 0.8):
        self.base_url = (base_url or settings.caixa_base_url).rstrip("/")
        self.max_retries = settings.http_max_retries if max_retries is None else max_retries
        self.backoff_base = backoff_base
        self.breaker = CircuitBreaker()
        self._client = httpx.Client(
            timeout=settings.http_timeout, transport=transport, follow_redirects=True,
            headers={"Accept": "application/json", "User-Agent": "LotoMindAI/1.0 (+coletor de resultados)"},
        )

    def close(self) -> None:
        self._client.close()

    def url_for(self, slug: str, number: int | None = None) -> str:
        return f"{self.base_url}/{slug}/" + ("" if number is None else str(number))

    def _get(self, url: str) -> dict[str, Any]:
        last: CaixaUnavailable | None = None
        for attempt in range(self.max_retries + 1):
            self.breaker.check()
            try:
                r = self._client.get(url)
                if r.status_code == 404:
                    self.breaker.record(True)
                    raise ContestNotFound("not_found", f"404 em {url}", 404)
                if r.status_code in (429, 500, 502, 503, 504) or r.status_code >= 500:
                    raise CaixaUnavailable("http", f"HTTP {r.status_code} em {url}", r.status_code)
                if r.status_code != 200:
                    self.breaker.record(False)
                    raise CaixaUnavailable("http", f"HTTP {r.status_code} em {url}", r.status_code)
                data = r.json()
                if not isinstance(data, dict) or "numero" not in data:
                    raise CaixaUnavailable("parse", f"Resposta sem campo 'numero' em {url}")
                self.breaker.record(True)
                return data
            except ContestNotFound:
                raise
            except CaixaUnavailable as e:
                last = e
                if e.kind == "circuit_open" or (e.status and 400 <= e.status < 500 and e.status != 429):
                    raise
            except httpx.TimeoutException as e:
                last = CaixaUnavailable("timeout", f"Timeout em {url}: {e}")
            except (httpx.HTTPError, ValueError) as e:
                last = CaixaUnavailable("network", f"{type(e).__name__} em {url}: {e}")
            self.breaker.record(False)
            if attempt < self.max_retries:
                time.sleep(self.backoff_base * (2 ** attempt) + random.uniform(0, 0.5))
        assert last is not None
        raise last

    def fetch_raw(self, slug: str, number: int | None = None) -> tuple[dict[str, Any], str]:
        url = self.url_for(slug, number)
        return self._get(url), url


# ------------------------------------------------------------------ parsing
def _parse_date(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return datetime.strptime(s.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def _ints(values: list | None) -> list[int] | None:
    if not values:
        return None
    return [int(str(v).strip()) for v in values]


def parse_contest(rules: LotteryRules, d: dict[str, Any]) -> ParsedContest:
    """Converte e VALIDA o payload oficial. Lança ValueError se for inconsistente com as regras."""
    number = int(d["numero"])
    nums = _ints(d.get("listaDezenas"))
    if not nums:
        raise ValueError(f"Concurso {number}: listaDezenas vazia")
    nums = sorted(nums)
    rules.validate_numbers(nums, expected=rules.draw_size)
    order = _ints(d.get("dezenasSorteadasOrdemSorteio"))
    if order and sorted(order) != nums:
        order = None  # alguns concursos antigos trazem ordem inconsistente; não é usada em estatística
    second = None
    if rules.draws_per_contest == 2:
        second = _ints(d.get("listaDezenasSegundoSorteio"))
        if not second:
            raise ValueError(f"Concurso {number}: segundo sorteio ausente")
        second = rules.validate_numbers(sorted(second), expected=rules.draw_size)

    extras: list[str] | None = None
    if rules.slug == "maismilionaria":
        tre = _ints(d.get("trevosSorteados"))
        if not tre or len(tre) != 2 or any(t < 1 or t > 6 for t in tre):
            raise ValueError(f"Concurso {number}: trevos inválidos {tre}")
        extras = [str(t) for t in sorted(tre)]
    elif rules.slug in ("diadesorte", "timemania"):
        raw = (d.get("nomeTimeCoracaoMesSorte") or "").replace("\x00", "").strip()
        if raw:
            extras = [" ".join(raw.split())]

    prizes = []
    for p in d.get("listaRateioPremio") or []:
        prizes.append({
            "faixa": int(p.get("faixa")),
            "description": str(p.get("descricaoFaixa") or "").strip()[:100],
            "winners": int(p.get("numeroDeGanhadores") or 0),
            "prize_value": float(p.get("valorPremio") or 0.0),
        })
    complete = bool(prizes) and any(p["winners"] > 0 or p["prize_value"] > 0 for p in prizes)

    return ParsedContest(
        lottery=rules.slug, number=number, draw_date=_parse_date(d.get("dataApuracao")),
        numbers=nums, numbers_draw_order=order, numbers_second=second, extras=extras,
        accumulated=d.get("acumulado"), total_collected=d.get("valorArrecadado"),
        next_estimate=d.get("valorEstimadoProximoConcurso"),
        location=(d.get("nomeMunicipioUFSorteio") or d.get("localSorteio") or None),
        prizes=prizes, prizes_complete=complete, latest_flag=bool(d.get("ultimoConcurso")),
    )


def month_index(name: str | None) -> int | None:
    if not name:
        return None
    n = name.strip().lower()
    return MONTHS.index(n) + 1 if n in MONTHS else None
