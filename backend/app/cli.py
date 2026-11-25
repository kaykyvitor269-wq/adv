"""CLI operacional:  python -m app.cli sync [--lottery megasena] [--max N]
                    python -m app.cli status
"""
from __future__ import annotations

import argparse
import json

from sqlalchemy import func, select

from .collector.importer import sync_lottery
from .core.config import settings
from .core.db import SessionLocal, init_db
from .core.logging import setup_logging
from .lotteries.rules import LOTTERIES
from .models import Contest


def main() -> None:
    setup_logging(settings.log_level)
    ap = argparse.ArgumentParser(prog="lotomind")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("sync", help="importa/atualiza resultados oficiais")
    sp.add_argument("--lottery", choices=list(LOTTERIES), action="append")
    sp.add_argument("--max", type=int, default=None, help="limite de concursos por modalidade nesta execução")
    sp.add_argument("--concurrency", type=int, default=None)
    sub.add_parser("status", help="mostra contagem de concursos armazenados")
    args = ap.parse_args()
    init_db()
    if args.cmd == "sync":
        for slug in args.lottery or list(LOTTERIES):
            r = sync_lottery(SessionLocal, slug, max_contests=args.max, concurrency=args.concurrency)
            print(json.dumps(r.__dict__, ensure_ascii=False))
    else:
        with SessionLocal() as s:
            for slug in LOTTERIES:
                n, mx = s.execute(select(func.count(), func.max(Contest.number)).where(Contest.lottery == slug)).one()
                print(f"{slug:15s} {n:6d} concursos (máx {mx})")


if __name__ == "__main__":
    main()
