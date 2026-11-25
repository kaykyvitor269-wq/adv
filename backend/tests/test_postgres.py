"""Executado apenas com DATABASE_URL apontando para PostgreSQL (CI / docker)."""
import os

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

url = os.getenv("DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not url.startswith("postgresql"), reason="requer PostgreSQL")


def test_trigger_blocks_changes_to_official_numbers():
    from app.core.db import Base, init_db, make_engine
    from app.models import Contest
    eng = make_engine(url)
    Base.metadata.drop_all(eng)
    init_db(eng)
    S = sessionmaker(bind=eng)
    with S() as s:
        s.add(Contest(lottery="megasena", number=1, numbers=[1, 2, 3, 4, 5, 6], source="t", payload_sha256="x"))
        s.commit()
        c = s.scalar(select(Contest))
        c.prizes_complete = True          # metadados podem mudar
        s.commit()
        c.numbers = [1, 2, 3, 4, 5, 7]
        with pytest.raises(DBAPIError):
            s.commit()
        s.rollback()
        with pytest.raises(DBAPIError):
            s.execute(text("DELETE FROM contests"))
            s.commit()
