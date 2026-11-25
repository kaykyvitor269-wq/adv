import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.deps import db, heavy_limit
from app.collector.caixa_client import CaixaClient
from app.collector.importer import sync_lottery
from app.intelligence.agent import Intelligence, detect_lottery, parse_intent
from app.main import app
from app.models import Contest

from .conftest import FakeCaixa


@pytest.fixture()
def client(session_factory):
    fake = FakeCaixa("lotofacil", 150)
    sync_lottery(session_factory, "lotofacil",
                 client=CaixaClient(base_url="https://fake/api", transport=fake.transport(), max_retries=0))

    def _db():
        with session_factory() as s:
            yield s
    app.dependency_overrides[db] = _db
    app.dependency_overrides[heavy_limit] = lambda: None
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_intents():
    assert parse_intent("Quais dezenas tiveram maior frequência nos últimos 100 concursos?").name == "frequency"
    assert parse_intent("Quais dezenas tiveram maior frequência nos últimos 100 concursos?").params["window"] == 100
    assert parse_intent("Qual foi a distribuição de pares e ímpares?").name == "parity"
    assert parse_intent("Quais estratégias tiveram melhor desempenho no backtesting?").name == "backtest"
    assert parse_intent("Como distribuir 20 jogos para maximizar a diversidade?").name == "diversify"
    assert parse_intent("Qual a probabilidade matemática de acertar 11, 12, 13, 14 ou 15 pontos?").params["hits"] == [11, 12, 13, 14, 15]
    assert parse_intent("Qual o custo e a cobertura de determinada estratégia?").name == "cost"
    assert parse_intent("Quais os trios mais frequentes?").name == "combos"
    assert parse_intent("qual número vai sair amanhã?").name == "prediction_question"
    assert detect_lottery("resultado da dupla sena") == "duplasena"
    assert detect_lottery("mega-sena da virada") == "megasena"
    assert detect_lottery("+Milionária") == "maismilionaria"


def test_agent_is_read_only_and_logged(session_factory, client):
    with session_factory() as s:
        before = s.scalar(select(func.count()).select_from(Contest))
        ag = Intelligence(s)
        r = ag.ask("Quais dezenas tiveram maior frequência nos últimos 100 concursos?")
        assert r["provenance"]["contests_used"] == {"from": 51, "to": 150, "n": 100}
        assert "qui-quadrado" in r["answer"]
        ag.ask("Qual dezena vai sair no próximo concurso?")
        assert s.scalar(select(func.count()).select_from(Contest)) == before
        from app.models import AnalysisLog
        assert s.scalar(select(func.count()).select_from(AnalysisLog)) == 2


def test_agent_without_data_says_so(session_factory):
    with session_factory() as s:
        r = Intelligence(s).ask("frequência da mega-sena")
        assert "Ainda não há concursos oficiais" in r["answer"]


def test_api_endpoints(client):
    assert client.get("/api/health").json()["status"] == "ok"
    lots = {x["slug"]: x for x in client.get("/api/lotteries").json()}
    assert lots["lotofacil"]["stored_contests"] == 150 and lots["megasena"]["stored_contests"] == 0
    assert client.get("/api/lotteries/megasena/stats/frequency").status_code == 503   # sem dados: não inventa
    assert client.get("/api/lotteries/lotofacil/stats/frequency?window=50").json()["n_contests"] == 50
    assert client.get("/api/lotteries/lotofacil/stats/frequency?start=10&end=19").json()["n_contests"] == 10
    assert client.get("/api/lotteries/lotofacil/stats/nada").status_code == 404
    assert client.get("/api/lotteries/xx/contests").status_code == 404
    g = client.post("/api/generate", json={"lottery": "lotofacil", "strategy": "cobertura", "n_games": 5, "simulations": 2000})
    assert g.status_code == 200 and len(g.json()["games"]) == 5
    assert client.post("/api/generate", json={"lottery": "lotofacil", "numbers_per_game": 30}).status_code == 422
    assert client.post("/api/generate", json={"lottery": "nope"}).status_code == 422
    b = client.post("/api/backtest", json={"lottery": "lotofacil", "test_contests": 20, "repetitions": 1, "n_games": 3})
    assert b.status_code == 200 and b.json()["test_range"]["to"] == 150
    a = client.post("/api/intelligence/ask", json={"question": "probabilidade de 15 pontos", "lottery": "lotofacil"})
    assert "3.268.760" in a.json()["answer"]
    assert client.post("/api/sync/lotofacil").status_code == 403


def test_auth_and_favorites(client):
    assert client.get("/api/favorites").status_code == 401
    t = client.post("/api/auth/register", json={"email": "u@example.com", "password": "12345678"}).json()["token"]
    assert client.post("/api/auth/register", json={"email": "u@example.com", "password": "12345678"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "u@example.com", "password": "errada123"}).status_code == 401
    h = {"Authorization": f"Bearer {t}"}
    assert client.post("/api/favorites", json={"lottery": "megasena", "numbers": [1, 2, 3, 4, 5, 70]}, headers=h).status_code == 422
    fid = client.post("/api/favorites", json={"lottery": "megasena", "numbers": [6, 5, 4, 3, 2, 1]}, headers=h).json()["id"]
    favs = client.get("/api/favorites", headers=h).json()
    assert favs[0]["numbers"] == [1, 2, 3, 4, 5, 6] and favs[0]["cost"] == 6.0
    t2 = client.post("/api/auth/register", json={"email": "v@example.com", "password": "12345678"}).json()["token"]
    assert client.delete(f"/api/favorites/{fid}", headers={"Authorization": f"Bearer {t2}"}).status_code == 404
    assert client.delete(f"/api/favorites/{fid}", headers=h).status_code == 200


def test_pdf_export(client):
    r = client.post("/api/export/pdf", json={"lottery": "megasena", "games": [{"numbers": [1, 2, 3, 4, 5, 6]}]})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
