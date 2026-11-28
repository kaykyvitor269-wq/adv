import sys

import pytest

from app import cli
from app.collector.importer import SyncResult


def _run(monkeypatch, tmp_path, statuses, argv_extra=()):
    calls = {"revalidated": []}

    def fake_sync(_sf, slug, **_kw):
        st, ins = statuses[slug]
        return SyncResult(slug, st, 10 if st != "failed" else None, ins, 0, 0, f"msg {slug}", 1)

    monkeypatch.setattr(cli, "sync_lottery", fake_sync)
    monkeypatch.setattr(cli, "init_db", lambda: None)
    import app.scheduler as sch
    monkeypatch.setattr(sch, "revalidate", lambda slug: calls["revalidated"].append(slug))
    summary = tmp_path / "summary.md"
    argv = ["lotomind", "sync", "--summary", str(summary)]
    for slug in statuses:
        argv += ["--lottery", slug]
    monkeypatch.setattr(sys, "argv", argv + list(argv_extra))
    return calls, summary


def test_revalidates_only_when_new_contests(monkeypatch, tmp_path):
    calls, summary = _run(monkeypatch, tmp_path, {"megasena": ("ok", 2), "quina": ("ok", 0)}, ["--revalidate"])
    cli.main()
    assert calls["revalidated"] == ["megasena"]
    text = summary.read_text(encoding="utf-8")
    assert "| Mega-Sena | ok | 10 | 2 |" in text and "| Quina | ok |" in text


def test_fail_if_unavailable_exits_1_and_keeps_other_lotteries(monkeypatch, tmp_path):
    calls, summary = _run(monkeypatch, tmp_path, {"megasena": ("failed", 0), "quina": ("ok", 1)},
                          ["--fail-if-unavailable", "--revalidate"])
    with pytest.raises(SystemExit) as e:
        cli.main()
    assert e.value.code == 1
    assert calls["revalidated"] == ["quina"]           # a falha numa modalidade não interrompe as demais
    assert "msg megasena" in summary.read_text(encoding="utf-8")


def test_partial_is_not_a_failure(monkeypatch, tmp_path):
    # 'partial' (ex.: concurso rejeitado pela validação, como a Timemania 1307) não deve derrubar o job
    _run(monkeypatch, tmp_path, {"timemania": ("partial", 0)}, ["--fail-if-unavailable"])
    cli.main()
