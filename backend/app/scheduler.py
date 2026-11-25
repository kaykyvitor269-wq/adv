"""Tarefas agendadas: sincronização com a Caixa e revalidação estatística após novos concursos."""
from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.schedulers.blocking import BlockingScheduler

from .backtest.engine import BacktestRequest, run_backtest
from .analytics.data import load_drawset
from .collector.importer import sync_lottery
from .core.config import settings
from .core.db import SessionLocal
from .intelligence.agent import build_report
from .lotteries.rules import LOTTERIES
from .models import BacktestRun

log = logging.getLogger("lotomind.scheduler")


def revalidate(slug: str) -> None:
    """'Aprender com novos dados' = revalidar estratégias fora da amostra com o histórico atualizado."""
    with SessionLocal() as s:
        ds = load_drawset(s, slug)
        if len(ds) < 80:
            return
        res = run_backtest(BacktestRequest(slug, ["historica", "par_impar", "faixas", "diversificacao", "cobertura", "hibrida"],
                                           n_games=10, test_contests=60, repetitions=1), ds)
        s.add(BacktestRun(lottery=slug, params=res["params"], data_until_contest=ds.last_contest, result=res))
        s.commit()
        build_report(s, slug)


def sync_all() -> None:
    for slug in LOTTERIES:
        try:
            r = sync_lottery(SessionLocal, slug)
            if r.inserted > 0:
                revalidate(slug)
        except Exception:  # noqa: BLE001 — um erro numa modalidade não pode parar as outras
            log.exception("falha no job de sincronização", extra={"ctx": {"lottery": slug}})


def start_background() -> BackgroundScheduler:
    sch = BackgroundScheduler(timezone="America/Sao_Paulo")
    sch.add_job(sync_all, "interval", minutes=settings.sync_interval_minutes, id="sync_all",
                max_instances=1, coalesce=True, next_run_time=None)
    sch.start()
    return sch


def run_forever() -> None:
    from datetime import datetime
    sch = BlockingScheduler(timezone="America/Sao_Paulo")
    sch.add_job(sync_all, "interval", minutes=settings.sync_interval_minutes, id="sync_all",
                max_instances=1, coalesce=True, next_run_time=datetime.now())
    sch.start()
