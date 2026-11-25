from __future__ import annotations

import json
import os

os.environ.setdefault("SCHEDULER_ENABLED", "false")
os.environ.setdefault("DATABASE_URL", "sqlite://")

import httpx
import numpy as np
import pytest
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from app.core.db import Base
from app.lotteries.rules import get_rules


@pytest.fixture()
def session_factory():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    from app import models  # noqa: F401
    Base.metadata.create_all(eng)
    yield sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
    eng.dispose()


def fake_payload(slug: str, number: int, seed: int | None = None, latest: bool = False) -> dict:
    """Payload no FORMATO da API Caixa com dezenas SINTÉTICAS (somente para testes)."""
    r = get_rules(slug)
    rng = np.random.default_rng(seed if seed is not None else number)
    nums = sorted(rng.choice(np.arange(r.min_number, r.max_number + 1), r.draw_size, replace=False).tolist())
    d = {
        "numero": number, "dataApuracao": "01/01/2020", "listaDezenas": [f"{n:02d}" for n in nums],
        "dezenasSorteadasOrdemSorteio": [f"{n:02d}" for n in nums], "acumulado": False, "ultimoConcurso": latest,
        "listaRateioPremio": [{"faixa": t.faixa, "descricaoFaixa": t.label, "numeroDeGanhadores": 1, "valorPremio": 10.0 * t.faixa}
                              for t in r.tiers],
        "valorArrecadado": 1000.0, "valorEstimadoProximoConcurso": 2000.0, "nomeMunicipioUFSorteio": "SÃO PAULO, SP",
        "listaDezenasSegundoSorteio": None, "trevosSorteados": None, "nomeTimeCoracaoMesSorte": "\x00\x00",
    }
    if r.draws_per_contest == 2:
        sec = sorted(rng.choice(np.arange(r.min_number, r.max_number + 1), r.draw_size, replace=False).tolist())
        d["listaDezenasSegundoSorteio"] = [f"{n:02d}" for n in sec]
    if slug == "maismilionaria":
        d["trevosSorteados"] = [str(x) for x in sorted(rng.choice(np.arange(1, 7), 2, replace=False).tolist())]
    if slug == "diadesorte":
        d["nomeTimeCoracaoMesSorte"] = "Março"
    return d


class FakeCaixa:
    """Transporte httpx simulado. Permite injetar falhas por URL."""
    def __init__(self, slug: str, latest: int, fail: dict[int | None, list[int]] | None = None):
        self.slug, self.latest = slug, latest
        self.fail = fail or {}
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        parts = request.url.path.rstrip("/").split("/")
        num = int(parts[-1]) if parts[-1].isdigit() else None
        seq = self.fail.get(num)
        if seq:
            code = seq.pop(0)
            return httpx.Response(code, text="erro simulado")
        n = num or self.latest
        if n > self.latest:
            return httpx.Response(404)
        return httpx.Response(200, content=json.dumps(fake_payload(self.slug, n, latest=num is None)))

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
