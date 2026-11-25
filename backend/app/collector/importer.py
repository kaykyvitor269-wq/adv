"""Importação idempotente do histórico oficial.

Garantias:
  * Unicidade (lottery, number) no banco -> sem duplicidade.
  * Dezenas sorteadas são IMUTÁVEIS: se a fonte divergir de um registro existente, nada é
    sobrescrito; um CollectionError(kind='conflict') é registrado para auditoria.
  * Rateio de prêmios pode ser complementado enquanto prizes_complete=False (a Caixa
    divulga o rateio algumas horas depois do sorteio).
  * Toda execução gera um SyncRun com origem, horário, contagens e status.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..core.config import settings
from ..lotteries.rules import LOTTERIES, get_rules
from ..models import CollectionError, Contest, PrizeTier, SyncRun, utcnow
from .caixa_client import CaixaClient, CaixaUnavailable, ContestNotFound, ParsedContest, parse_contest

log = logging.getLogger("lotomind.importer")
_locks = {slug: threading.Lock() for slug in LOTTERIES}


@dataclass
class SyncResult:
    lottery: str
    status: str
    latest_official: int | None
    inserted: int
    updated: int
    failed: int
    message: str
    sync_run_id: int


def _sha(d: dict) -> str:
    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def upsert_contest(s: Session, pc: ParsedContest, raw: dict, source: str, run_id: int | None) -> str:
    """Retorna 'inserted' | 'updated' | 'unchanged' | 'conflict'."""
    existing = s.scalar(select(Contest).where(Contest.lottery == pc.lottery, Contest.number == pc.number))
    if existing is None:
        c = Contest(
            lottery=pc.lottery, number=pc.number, draw_date=pc.draw_date, numbers=pc.numbers,
            numbers_draw_order=pc.numbers_draw_order, numbers_second=pc.numbers_second, extras=pc.extras,
            accumulated=pc.accumulated, total_collected=pc.total_collected, next_estimate=pc.next_estimate,
            location=pc.location, prizes_complete=pc.prizes_complete, source=source, payload_sha256=_sha(raw),
        )
        c.prizes = [PrizeTier(**p) for p in pc.prizes]
        s.add(c)
        return "inserted"

    if existing.numbers != pc.numbers or (existing.numbers_second or None) != (pc.numbers_second or None):
        s.add(CollectionError(
            lottery=pc.lottery, contest_number=pc.number, sync_run_id=run_id, kind="conflict",
            detail=f"Fonte retornou dezenas {pc.numbers} diferentes das armazenadas {existing.numbers}. "
                   "Registro oficial preservado; revisão manual necessária.",
        ))
        return "conflict"

    if existing.prizes_complete:
        return "unchanged"
    # Complementa rateio / metadados (nunca as dezenas)
    existing.prizes.clear()
    s.flush()
    existing.prizes.extend(PrizeTier(**p) for p in pc.prizes)
    existing.prizes_complete = pc.prizes_complete
    existing.accumulated = pc.accumulated
    existing.total_collected = pc.total_collected
    existing.next_estimate = pc.next_estimate
    existing.extras = existing.extras or pc.extras
    existing.payload_sha256 = _sha(raw)
    existing.source = source
    existing.updated_at = utcnow()
    return "updated"


def find_missing(s: Session, slug: str, latest: int) -> list[int]:
    have = set(s.scalars(select(Contest.number).where(Contest.lottery == slug)))
    return [n for n in range(1, latest + 1) if n not in have]


def incomplete_prizes(s: Session, slug: str) -> list[int]:
    return list(s.scalars(select(Contest.number).where(
        Contest.lottery == slug, Contest.prizes_complete.is_(False)).order_by(Contest.number.desc()).limit(200)))


def sync_lottery(session_factory: sessionmaker, slug: str, client: CaixaClient | None = None,
                 max_contests: int | None = None, concurrency: int | None = None) -> SyncResult:
    rules = get_rules(slug)
    own_client = client is None
    client = client or CaixaClient()
    lock = _locks[slug]
    if not lock.acquire(blocking=False):
        raise RuntimeError(f"Sincronização de {slug} já em andamento")
    try:
        with session_factory() as s:
            run = SyncRun(lottery=slug, source=client.url_for(slug))
            s.add(run)
            s.commit()
            run_id = run.id

        def record_error(kind: str, detail: str, number: int | None) -> None:
            with session_factory() as s2:
                s2.add(CollectionError(lottery=slug, contest_number=number, sync_run_id=run_id, kind=kind, detail=detail[:2000]))
                s2.commit()

        # 1) Descobre o último concurso oficial
        try:
            raw_latest, url_latest = client.fetch_raw(slug)
            latest_pc = parse_contest(rules, raw_latest)
        except (CaixaUnavailable, ValueError) as e:
            kind = getattr(e, "kind", "parse")
            record_error(kind, str(e), None)
            with session_factory() as s:
                r = s.get(SyncRun, run_id)
                r.status, r.finished_at = "failed", utcnow()
                r.message = f"Fonte oficial indisponível ou inválida: {e}. Nenhum dado foi alterado."
                s.commit()
                return SyncResult(slug, "failed", None, 0, 0, 0, r.message, run_id)

        inserted = updated = failed = 0
        with session_factory() as s:
            res = upsert_contest(s, latest_pc, raw_latest, url_latest, run_id)
            s.commit()
            inserted += res == "inserted"
            updated += res == "updated"
            failed += res == "conflict"
            missing = find_missing(s, slug, latest_pc.number)
            todo = sorted(set(missing) | set(incomplete_prizes(s, slug)) - {latest_pc.number}, reverse=True)
        if max_contests is not None:
            todo = todo[:max_contests]

        def work(n: int):
            try:
                raw, url = client.fetch_raw(slug, n)
                return n, parse_contest(rules, raw), raw, url, None
            except ContestNotFound as e:
                return n, None, None, None, ("not_found", str(e))
            except CaixaUnavailable as e:
                return n, None, None, None, (e.kind, e.detail)
            except (ValueError, KeyError, TypeError) as e:
                return n, None, None, None, ("validation", f"Concurso {n}: {e}")

        with ThreadPoolExecutor(max_workers=concurrency or settings.import_concurrency) as ex:
            futures = [ex.submit(work, n) for n in todo]
            batch: list = []
            for f in as_completed(futures):
                batch.append(f.result())
                if len(batch) >= 50:
                    i, u, fl = _flush(session_factory, slug, batch, run_id)
                    inserted, updated, failed = inserted + i, updated + u, failed + fl
                    batch = []
            if batch:
                i, u, fl = _flush(session_factory, slug, batch, run_id)
                inserted, updated, failed = inserted + i, updated + u, failed + fl

        status = "ok" if failed == 0 else "partial"
        msg = (f"Último concurso oficial: {latest_pc.number}. Inseridos {inserted}, atualizados {updated}, "
               f"falhas {failed}. Pendentes nesta execução: {len(todo)}.")
        with session_factory() as s:
            r = s.get(SyncRun, run_id)
            r.status, r.finished_at, r.latest_official = status, utcnow(), latest_pc.number
            r.inserted, r.updated, r.failed, r.message = inserted, updated, failed, msg
            s.commit()
        log.info("sync concluído", extra={"ctx": {"lottery": slug, "status": status, "inserted": inserted,
                                                  "updated": updated, "failed": failed}})
        return SyncResult(slug, status, latest_pc.number, inserted, updated, failed, msg, run_id)
    finally:
        lock.release()
        if own_client:
            client.close()


def _flush(session_factory, slug: str, batch, run_id: int) -> tuple[int, int, int]:
    ins = upd = fail = 0
    with session_factory() as s:
        for n, pc, raw, url, err in batch:
            if err:
                fail += 1
                s.add(CollectionError(lottery=slug, contest_number=n, sync_run_id=run_id,
                                      kind=err[0], detail=err[1][:2000]))
                continue
            res = upsert_contest(s, pc, raw, url, run_id)
            ins += res == "inserted"
            upd += res == "updated"
            fail += res == "conflict"
        s.commit()
    return ins, upd, fail
