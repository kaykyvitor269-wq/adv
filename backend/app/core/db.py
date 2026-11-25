from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _fk_on(dbapi_conn, _):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()
    return eng


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def init_db(eng: Engine | None = None) -> None:
    from .. import models  # noqa: F401  (registra as tabelas)

    eng = eng or engine
    Base.metadata.create_all(eng)
    if eng.dialect.name == "postgresql":
        _install_pg_guards(eng)


IMMUTABILITY_SQL = """
CREATE OR REPLACE FUNCTION lotomind_protect_official() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Resultados oficiais não podem ser excluídos (concurso % de %)', OLD.number, OLD.lottery;
  END IF;
  IF NEW.lottery <> OLD.lottery OR NEW.number <> OLD.number
     OR NEW.numbers::text <> OLD.numbers::text
     OR COALESCE(NEW.numbers_second::text, '') <> COALESCE(OLD.numbers_second::text, '') THEN
    RAISE EXCEPTION 'Dezenas oficiais são imutáveis (concurso % de %)', OLD.number, OLD.lottery;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_protect_official ON contests;
CREATE TRIGGER trg_protect_official BEFORE UPDATE OR DELETE ON contests
  FOR EACH ROW EXECUTE FUNCTION lotomind_protect_official();
"""


def _install_pg_guards(eng: Engine) -> None:
    """Defesa em profundidade: o próprio banco recusa alteração/exclusão de dezenas oficiais."""
    from sqlalchemy import text
    with eng.begin() as conn:
        conn.execute(text(IMMUTABILITY_SQL))
