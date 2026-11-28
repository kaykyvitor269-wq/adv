"""CLI operacional:  python -m app.cli sync [--lottery megasena] [--max N]
                    python -m app.cli status
"""
from __future__ import annotations

import argparse
import json
import sys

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
    sp.add_argument("--revalidate", action="store_true",
                    help="após inserir concursos novos, revalida as estratégias (backtest) e gera o relatório — igual ao worker")
    sp.add_argument("--summary", default=None, help="arquivo Markdown onde acrescentar um resumo (ex.: $GITHUB_STEP_SUMMARY)")
    sp.add_argument("--fail-if-unavailable", action="store_true",
                    help="encerra com código 1 se a fonte oficial estiver indisponível para alguma modalidade")
    sub.add_parser("status", help="mostra contagem de concursos armazenados")
    args = ap.parse_args()
    init_db()
    if args.cmd == "sync":
        results = []
        for slug in args.lottery or list(LOTTERIES):
            row = {"lottery": slug, "status": "error", "latest_official": None, "inserted": 0, "updated": 0,
                   "failed": 0, "message": "", "revalidated": False}
            try:
                r = sync_lottery(SessionLocal, slug, max_contests=args.max, concurrency=args.concurrency)
                row.update(r.__dict__)
                if args.revalidate and r.inserted > 0:
                    from .scheduler import revalidate
                    revalidate(slug)
                    row["revalidated"] = True
            except Exception as e:  # noqa: BLE001 — uma modalidade com erro não interrompe as demais
                row["message"] = f"{type(e).__name__}: {e}"
            results.append(row)
            print(json.dumps(row, ensure_ascii=False, default=str))
        if args.summary:
            _write_summary(args.summary, results)
        if args.fail_if_unavailable and any(r["status"] in ("failed", "error") for r in results):
            sys.exit(1)
    else:
        with SessionLocal() as s:
            for slug in LOTTERIES:
                n, mx = s.execute(select(func.count(), func.max(Contest.number)).where(Contest.lottery == slug)).one()
                print(f"{slug:15s} {n:6d} concursos (máx {mx})")


def _write_summary(path: str, results: list[dict]) -> None:
    lines = ["## Sincronização de resultados oficiais (Caixa)", "",
             "| Modalidade | Status | Último oficial | Inseridos | Atualizados | Falhas | Revalidado |",
             "|---|---|---:|---:|---:|---:|:---:|"]
    for r in results:
        lines.append(f"| {LOTTERIES[r['lottery']].name} | {r['status']} | {r['latest_official'] or '—'} | {r['inserted']} | "
                     f"{r['updated']} | {r['failed']} | {'✔' if r['revalidated'] else '—'} |")
    notes = [f"- **{LOTTERIES[r['lottery']].name}**: {r['message']}" for r in results if r["status"] != "ok" and r["message"]]
    if notes:
        lines += ["", "### Detalhes", *notes]
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
