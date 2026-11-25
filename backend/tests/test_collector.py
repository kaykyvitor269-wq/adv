from sqlalchemy import func, select

from app.collector.caixa_client import CaixaClient, parse_contest
from app.collector.importer import sync_lottery
from app.lotteries.rules import get_rules
from app.models import CollectionError, Contest, PrizeTier, SyncRun

from .conftest import FakeCaixa, fake_payload


def client_for(fake: FakeCaixa) -> CaixaClient:
    return CaixaClient(base_url="https://fake/api", transport=fake.transport(), max_retries=2, backoff_base=0.0)


def count(sf, slug):
    with sf() as s:
        return s.scalar(select(func.count()).select_from(Contest).where(Contest.lottery == slug))


def test_full_import_and_idempotency(session_factory):
    fake = FakeCaixa("megasena", 40)
    r = sync_lottery(session_factory, "megasena", client=client_for(fake), concurrency=4)
    assert r.status == "ok" and r.inserted == 40 and count(session_factory, "megasena") == 40
    r2 = sync_lottery(session_factory, "megasena", client=client_for(fake), concurrency=4)
    assert r2.inserted == 0 and count(session_factory, "megasena") == 40   # sem duplicidade
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(PrizeTier)) == 40 * 3
        run = s.scalars(select(SyncRun).order_by(SyncRun.id.desc())).first()
        assert run.status == "ok" and run.latest_official == 40 and "fake" in run.source


def test_incremental_detects_new_contests(session_factory):
    fake = FakeCaixa("quina", 10)
    sync_lottery(session_factory, "quina", client=client_for(fake))
    fake.latest = 13
    r = sync_lottery(session_factory, "quina", client=client_for(fake))
    assert r.inserted == 3 and count(session_factory, "quina") == 13


def test_source_unavailable_reports_and_changes_nothing(session_factory):
    fake = FakeCaixa("lotofacil", 5, fail={None: [503, 503, 503]})
    r = sync_lottery(session_factory, "lotofacil", client=client_for(fake))
    assert r.status == "failed" and "indisponível" in r.message
    assert count(session_factory, "lotofacil") == 0
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(CollectionError)) == 1


def test_retry_recovers_transient_failure(session_factory):
    fake = FakeCaixa("lotofacil", 5, fail={3: [502]})
    r = sync_lottery(session_factory, "lotofacil", client=client_for(fake))
    assert r.status == "ok" and count(session_factory, "lotofacil") == 5


def test_persistent_failure_is_logged_and_retried_next_run(session_factory):
    fake = FakeCaixa("lotofacil", 5, fail={2: [500, 500, 500]})
    r = sync_lottery(session_factory, "lotofacil", client=client_for(fake))
    assert r.status == "partial" and r.failed == 1 and count(session_factory, "lotofacil") == 4
    r2 = sync_lottery(session_factory, "lotofacil", client=client_for(fake))
    assert r2.inserted == 1 and count(session_factory, "lotofacil") == 5


def test_official_numbers_are_immutable(session_factory):
    fake = FakeCaixa("megasena", 3)
    sync_lottery(session_factory, "megasena", client=client_for(fake))
    with session_factory() as s:
        c = s.scalar(select(Contest).where(Contest.number == 2))
        original = list(c.numbers)
        c.prizes_complete = False          # força reprocessamento
        s.commit()
    orig_handler = fake.handler

    def tampered(req):
        resp = orig_handler(req)
        if req.url.path.endswith("/2"):
            import json
            d = json.loads(resp.content)
            d["listaDezenas"] = ["01", "02", "03", "04", "05", "06"]
            return type(resp)(200, content=json.dumps(d))
        return resp
    fake.handler = tampered
    sync_lottery(session_factory, "megasena", client=client_for(fake))
    with session_factory() as s:
        assert s.scalar(select(Contest).where(Contest.number == 2)).numbers == original
        err = s.scalar(select(CollectionError).where(CollectionError.kind == "conflict"))
        assert err is not None and err.contest_number == 2


def test_parse_special_modalities():
    p = parse_contest(get_rules("maismilionaria"), fake_payload("maismilionaria", 1))
    assert len(p.extras) == 2
    p = parse_contest(get_rules("duplasena"), fake_payload("duplasena", 1))
    assert len(p.numbers_second) == 6
    p = parse_contest(get_rules("diadesorte"), fake_payload("diadesorte", 1))
    assert p.extras == ["Março"]
    bad = fake_payload("megasena", 1)
    bad["listaDezenas"] = ["01", "02", "03"]
    import pytest
    with pytest.raises(ValueError):
        parse_contest(get_rules("megasena"), bad)
