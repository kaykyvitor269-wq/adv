from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..analytics import stats
from ..analytics.data import load_drawset
from ..analytics.probability import tier_probabilities
from ..backtest.engine import BacktestRequest, run_backtest
from ..collector.importer import sync_lottery
from ..core.db import SessionLocal
from ..core.security import create_token, hash_password, verify_password
from ..export.pdf import games_pdf
from ..generator.service import GenerateRequest, generate
from ..generator.strategies import STRATEGIES
from ..intelligence.agent import Intelligence, build_report
from ..lotteries.rules import LOTTERIES, get_rules
from ..models import (AnalysisLog, BacktestRun, CollectionError, Contest, GenerationRun, SavedGame, SyncRun, User)
from .deps import current_user, db, heavy_limit, require_admin
from .schemas import AskIn, AuthIn, BacktestIn, FavoriteIn, GenerateIn, PdfIn

router = APIRouter(prefix="/api")


def _rules(slug: str):
    try:
        return get_rules(slug)
    except ValueError as e:
        raise HTTPException(404, str(e))


def _ds(s: Session, slug: str):
    _rules(slug)
    ds = load_drawset(s, slug)
    if not len(ds):
        raise HTTPException(503, f"Sem dados oficiais armazenados para {slug}. Aguarde/execute a sincronização com a Caixa.")
    return ds


def _bad(e: Exception):
    raise HTTPException(422, str(e))


# ------------------------------------------------------------------ meta
@router.get("/health")
def health(s: Session = Depends(db)):
    s.execute(select(1))
    return {"status": "ok", "time": datetime.now(timezone.utc).isoformat()}


@router.get("/strategies")
def strategies():
    return STRATEGIES


@router.get("/lotteries")
def lotteries(s: Session = Depends(db)):
    out = []
    for slug, r in LOTTERIES.items():
        n, mx, last_date = s.execute(select(func.count(), func.max(Contest.number), func.max(Contest.draw_date))
                                     .where(Contest.lottery == slug)).one()
        sync = s.scalar(select(SyncRun).where(SyncRun.lottery == slug).order_by(SyncRun.started_at.desc()).limit(1))
        out.append({**r.to_dict(), "stored_contests": n, "last_contest": mx,
                    "last_draw_date": last_date.isoformat() if last_date else None,
                    "last_sync": None if not sync else {
                        "status": sync.status, "started_at": sync.started_at.isoformat(),
                        "finished_at": sync.finished_at.isoformat() if sync.finished_at else None,
                        "latest_official": sync.latest_official, "message": sync.message, "source": sync.source}})
    return out


@router.get("/lotteries/{slug}")
def lottery(slug: str):
    return _rules(slug).to_dict()


# ------------------------------------------------------------------ concursos oficiais (somente leitura)
def _contest_out(c: Contest) -> dict:
    return {"number": c.number, "date": c.draw_date.isoformat() if c.draw_date else None, "numbers": c.numbers,
            "numbers_second": c.numbers_second, "extras": c.extras, "accumulated": c.accumulated,
            "total_collected": c.total_collected, "next_estimate": c.next_estimate, "location": c.location,
            "prizes_complete": c.prizes_complete, "source": c.source, "fetched_at": c.fetched_at.isoformat(),
            "prizes": [{"faixa": p.faixa, "description": p.description, "winners": p.winners, "value": p.prize_value}
                       for p in c.prizes]}


@router.get("/lotteries/{slug}/contests")
def contests(slug: str, limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0), s: Session = Depends(db)):
    _rules(slug)
    rows = s.scalars(select(Contest).where(Contest.lottery == slug).order_by(Contest.number.desc())
                     .offset(offset).limit(limit)).all()
    total = s.scalar(select(func.count()).where(Contest.lottery == slug))
    return {"total": total, "items": [_contest_out(c) for c in rows]}


@router.get("/lotteries/{slug}/contests/{number}")
def contest(slug: str, number: int, s: Session = Depends(db)):
    c = s.scalar(select(Contest).where(Contest.lottery == slug, Contest.number == number))
    if not c:
        raise HTTPException(404, "Concurso não encontrado na base oficial armazenada.")
    return _contest_out(c)


# ------------------------------------------------------------------ estatística
def _window(ds, window: int | None, start: int | None, end: int | None):
    if start is not None or end is not None:
        lo = ds.until(start) if start else None
        i0 = len(lo) if lo is not None else 0
        i1 = len(ds.until(end + 1)) if end else len(ds)
        ds = ds.slice(i0, i1)
    return ds.last(window) if window else ds


@router.get("/lotteries/{slug}/stats/overview")
def st_overview(slug: str, s: Session = Depends(db)):
    return stats.overview(_ds(s, slug))


_STAT_FUNCS = {"frequency": stats.frequency, "delays": stats.delays, "parity": stats.parity, "ranges": stats.ranges,
               "sums": stats.sums, "repetition": stats.repetition, "consecutive": stats.consecutive,
               "spatial": stats.spatial}


@router.get("/lotteries/{slug}/stats/frequency-windows")
def st_windows(slug: str, s: Session = Depends(db)):
    return stats.frequency_windows(_ds(s, slug))


@router.get("/lotteries/{slug}/stats/persistence")
def st_persistence(slug: str, window: int = Query(100, ge=10, le=1000), s: Session = Depends(db)):
    return stats.frequency_persistence(_ds(s, slug), window)


@router.get("/lotteries/{slug}/stats/combinations")
def st_combos(slug: str, size: int = Query(2, ge=2, le=3), top: int = Query(20, ge=1, le=100),
              window: int | None = Query(None, ge=1), s: Session = Depends(db)):
    return stats.top_combinations(_ds(s, slug).last(window), size, top)


@router.get("/lotteries/{slug}/stats/intersection")
def st_inter(slug: str, a: int, b: int, s: Session = Depends(db)):
    try:
        return stats.intersection(_ds(s, slug), a, b)
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.get("/lotteries/{slug}/stats/{kind}")
def st_kind(slug: str, kind: str, window: int | None = Query(None, ge=1, le=10000),
            start: int | None = Query(None, ge=1), end: int | None = Query(None, ge=1), s: Session = Depends(db)):
    if kind not in _STAT_FUNCS:
        raise HTTPException(404, f"Análise desconhecida. Opções: {', '.join(_STAT_FUNCS)}")
    return _STAT_FUNCS[kind](_window(_ds(s, slug), window, start, end))


@router.get("/lotteries/{slug}/probability")
def probability(slug: str, k: int | None = None, extras: int = 0):
    r = _rules(slug)
    try:
        return tier_probabilities(r, k or r.bet_min, extras)
    except ValueError as e:
        _bad(e)


# ------------------------------------------------------------------ gerador
@router.post("/generate", dependencies=[Depends(heavy_limit)])
def gen(body: GenerateIn, s: Session = Depends(db)):
    rules = _rules(body.lottery)
    ds = load_drawset(s, body.lottery)
    try:
        res = generate(GenerateRequest(**body.model_dump()), rules, ds if len(ds) else None)
    except ValueError as e:
        _bad(e)
    run = GenerationRun(lottery=body.lottery, strategy=body.strategy, params=body.model_dump(), seed=res["seed"],
                        data_until_contest=res["history_until_contest"],
                        result={"games": [{"numbers": g["numbers"], "extras": g["extras"]} for g in res["games"]],
                                "portfolio": res["portfolio"]})
    s.add(run)
    s.commit()
    res["generation_run_id"] = run.id
    return res


# ------------------------------------------------------------------ backtesting
@router.post("/backtest", dependencies=[Depends(heavy_limit)])
def backtest(body: BacktestIn, s: Session = Depends(db)):
    ds = _ds(s, body.lottery)
    try:
        res = run_backtest(BacktestRequest(**body.model_dump()), ds)
    except ValueError as e:
        _bad(e)
    run = BacktestRun(lottery=body.lottery, params=res["params"], data_until_contest=ds.last_contest, result=res)
    s.add(run)
    s.commit()
    res["id"] = run.id
    return res


@router.get("/backtests")
def backtests(lottery: str | None = None, limit: int = Query(20, ge=1, le=100), s: Session = Depends(db)):
    q = select(BacktestRun).order_by(BacktestRun.created_at.desc()).limit(limit)
    if lottery:
        q = q.where(BacktestRun.lottery == lottery)
    return [{"id": r.id, "lottery": r.lottery, "created_at": r.created_at.isoformat(), "data_until_contest": r.data_until_contest,
             "params": r.params, "conclusion": r.result.get("conclusion"), "test_range": r.result.get("test_range")}
            for r in s.scalars(q)]


@router.get("/backtests/{bid}")
def backtest_get(bid: int, s: Session = Depends(db)):
    r = s.get(BacktestRun, bid)
    if not r:
        raise HTTPException(404, "Backtest não encontrado.")
    return {**r.result, "id": r.id, "created_at": r.created_at.isoformat()}


# ------------------------------------------------------------------ inteligência
@router.post("/intelligence/ask", dependencies=[Depends(heavy_limit)])
def ask(body: AskIn, s: Session = Depends(db)):
    try:
        return Intelligence(s).ask(body.question, body.lottery if body.lottery in LOTTERIES else "lotofacil")
    except ValueError as e:
        _bad(e)


@router.get("/intelligence/report/{slug}")
def report(slug: str, s: Session = Depends(db)):
    _rules(slug)
    try:
        return build_report(s, slug)
    except LookupError as e:
        raise HTTPException(503, str(e))


@router.get("/intelligence/logs")
def logs(limit: int = Query(30, ge=1, le=200), s: Session = Depends(db)):
    return [{"id": x.id, "created_at": x.created_at.isoformat(), "kind": x.kind, "lottery": x.lottery, "input": x.input,
             "intent": x.intent, "data_until_contest": x.data_until_contest}
            for x in s.scalars(select(AnalysisLog).order_by(AnalysisLog.id.desc()).limit(limit))]


# ------------------------------------------------------------------ coleta
@router.get("/sync/status")
def sync_status(limit: int = Query(30, ge=1, le=200), s: Session = Depends(db)):
    runs = s.scalars(select(SyncRun).order_by(SyncRun.started_at.desc()).limit(limit)).all()
    return [{"id": r.id, "lottery": r.lottery, "status": r.status, "started_at": r.started_at.isoformat(),
             "finished_at": r.finished_at.isoformat() if r.finished_at else None, "source": r.source,
             "latest_official": r.latest_official, "inserted": r.inserted, "updated": r.updated, "failed": r.failed,
             "message": r.message} for r in runs]


@router.get("/sync/errors")
def sync_errors(lottery: str | None = None, limit: int = Query(50, ge=1, le=500), s: Session = Depends(db)):
    q = select(CollectionError).order_by(CollectionError.id.desc()).limit(limit)
    if lottery:
        q = q.where(CollectionError.lottery == lottery)
    return [{"id": e.id, "lottery": e.lottery, "contest": e.contest_number, "kind": e.kind, "detail": e.detail,
             "occurred_at": e.occurred_at.isoformat(), "resolved": e.resolved} for e in s.scalars(q)]


@router.post("/sync/{slug}", dependencies=[Depends(require_admin)])
def sync_now(slug: str, bg: BackgroundTasks, max_contests: int | None = Query(None, ge=1)):
    _rules(slug)
    bg.add_task(sync_lottery, SessionLocal, slug, None, max_contests)
    return {"scheduled": True, "lottery": slug}


# ------------------------------------------------------------------ usuários / favoritos / PDF
@router.post("/auth/register")
def register(body: AuthIn, s: Session = Depends(db)):
    u = User(email=body.email.lower(), password_hash=hash_password(body.password))
    s.add(u)
    try:
        s.commit()
    except IntegrityError:
        s.rollback()
        raise HTTPException(409, "E-mail já cadastrado.")
    return {"token": create_token(u.id), "email": u.email}


@router.post("/auth/login")
def login(body: AuthIn, s: Session = Depends(db)):
    u = s.scalar(select(User).where(User.email == body.email.lower()))
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Credenciais inválidas.")
    return {"token": create_token(u.id), "email": u.email}


@router.get("/auth/me")
def me(u: User = Depends(current_user)):
    return {"id": u.id, "email": u.email}


@router.get("/favorites")
def favorites(u: User = Depends(current_user), s: Session = Depends(db)):
    return [{"id": f.id, "lottery": f.lottery, "numbers": f.numbers, "extras": f.extras, "strategy": f.strategy,
             "label": f.label, "created_at": f.created_at.isoformat(),
             "cost": get_rules(f.lottery).bet_cost(len(f.numbers), len(f.extras or []) if f.lottery == "maismilionaria" else 0)}
            for f in s.scalars(select(SavedGame).where(SavedGame.user_id == u.id).order_by(SavedGame.id.desc()))]


@router.post("/favorites")
def add_favorite(body: FavoriteIn, u: User = Depends(current_user), s: Session = Depends(db)):
    r = get_rules(body.lottery)
    try:
        nums = r.validate_numbers(body.numbers)
        r.validate_bet_size(len(nums), len(body.extras or []) if body.lottery == "maismilionaria" else 0)
    except ValueError as e:
        _bad(e)
    if s.scalar(select(func.count()).where(SavedGame.user_id == u.id)) >= 1000:
        raise HTTPException(400, "Limite de 1000 favoritos atingido.")
    existing = s.scalars(select(SavedGame.numbers).where(SavedGame.user_id == u.id, SavedGame.lottery == body.lottery))
    if any(list(x) == nums for x in existing):
        raise HTTPException(409, "Este jogo já está nos favoritos.")
    f = SavedGame(user_id=u.id, lottery=body.lottery, numbers=nums, extras=body.extras, strategy=body.strategy,
                  label=body.label, generation_run_id=body.generation_run_id)
    s.add(f)
    s.commit()
    return {"id": f.id}


@router.delete("/favorites/{fid}")
def del_favorite(fid: int, u: User = Depends(current_user), s: Session = Depends(db)):
    f = s.get(SavedGame, fid)
    if not f or f.user_id != u.id:
        raise HTTPException(404, "Favorito não encontrado.")
    s.delete(f)
    s.commit()
    return {"deleted": fid}


@router.post("/export/pdf")
def export_pdf(body: PdfIn):
    r = get_rules(body.lottery)
    games = []
    try:
        for g in body.games:
            r.validate_numbers(g.numbers)
            r.validate_bet_size(len(g.numbers), len(g.extras or []) if body.lottery == "maismilionaria" else 0)
            games.append(g.model_dump())
    except ValueError as e:
        _bad(e)
    pdf = games_pdf(body.lottery, games, body.title, {"strategy": body.strategy, "seed": body.seed})
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="lotomind-{body.lottery}.pdf"'})


@router.get("/generations")
def generations(lottery: str | None = None, limit: int = Query(10, ge=1, le=50), s: Session = Depends(db)):
    q = select(GenerationRun).order_by(GenerationRun.id.desc()).limit(limit)
    if lottery:
        q = q.where(GenerationRun.lottery == lottery)
    return [{"id": g.id, "lottery": g.lottery, "strategy": g.strategy, "seed": g.seed, "created_at": g.created_at.isoformat(),
             "data_until_contest": g.data_until_contest, "games": g.result.get("games", [])[:10],
             "n_games": len(g.result.get("games", [])), "portfolio": g.result.get("portfolio")} for g in s.scalars(q)]
