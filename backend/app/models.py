"""Modelo de dados.

Separação explícita:
  * Dados OFICIAIS: contests, prize_tiers (somente o coletor escreve; dezenas são imutáveis).
  * Dados OPERACIONAIS: sync_runs, collection_errors (rastreabilidade da coleta).
  * Dados SIMULADOS/USUÁRIO: generation_runs, saved_games, backtest_runs, analysis_logs.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .core.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- dados oficiais
class Contest(Base):
    __tablename__ = "contests"
    __table_args__ = (
        UniqueConstraint("lottery", "number", name="uq_contest_lottery_number"),
        Index("ix_contest_lottery_number", "lottery", "number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lottery: Mapped[str] = mapped_column(String(20), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    draw_date: Mapped[date | None] = mapped_column(Date)
    numbers: Mapped[list[int]] = mapped_column(JSON, nullable=False)            # ordenadas
    numbers_draw_order: Mapped[list[int] | None] = mapped_column(JSON)
    numbers_second: Mapped[list[int] | None] = mapped_column(JSON)             # Dupla Sena
    extras: Mapped[list[str] | None] = mapped_column(JSON)                     # trevos / mês / time
    accumulated: Mapped[bool | None] = mapped_column(Boolean)
    total_collected: Mapped[float | None] = mapped_column(Float)
    next_estimate: Mapped[float | None] = mapped_column(Float)
    location: Mapped[str | None] = mapped_column(String(200))
    prizes_complete: Mapped[bool] = mapped_column(Boolean, default=False)      # rateio já divulgado?
    source: Mapped[str] = mapped_column(String(300), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    prizes: Mapped[list["PrizeTier"]] = relationship(
        back_populates="contest", cascade="all, delete-orphan", order_by="PrizeTier.faixa"
    )


class PrizeTier(Base):
    __tablename__ = "prize_tiers"
    __table_args__ = (UniqueConstraint("contest_id", "faixa", name="uq_prize_contest_faixa"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contest_id: Mapped[int] = mapped_column(ForeignKey("contests.id", ondelete="CASCADE"), nullable=False)
    faixa: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(String(100), nullable=False)
    winners: Mapped[int] = mapped_column(Integer, nullable=False)
    prize_value: Mapped[float] = mapped_column(Float, nullable=False)

    contest: Mapped[Contest] = relationship(back_populates="prizes")


# ---------------------------------------------------------------- coleta / rastreabilidade
class SyncRun(Base):
    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lottery: Mapped[str] = mapped_column(String(20), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="running")   # running|ok|partial|failed
    source: Mapped[str] = mapped_column(String(300))
    latest_official: Mapped[int | None] = mapped_column(Integer)
    inserted: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str | None] = mapped_column(Text)


class CollectionError(Base):
    __tablename__ = "collection_errors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lottery: Mapped[str] = mapped_column(String(20), index=True)
    contest_number: Mapped[int | None] = mapped_column(Integer)
    sync_run_id: Mapped[int | None] = mapped_column(ForeignKey("sync_runs.id", ondelete="SET NULL"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(40))        # http|timeout|parse|conflict|validation
    detail: Mapped[str] = mapped_column(Text)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)


# ---------------------------------------------------------------- usuários e dados simulados
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(300), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GenerationRun(Base):
    __tablename__ = "generation_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    lottery: Mapped[str] = mapped_column(String(20))
    strategy: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict] = mapped_column(JSON)
    seed: Mapped[int] = mapped_column(Integer)
    data_until_contest: Mapped[int | None] = mapped_column(Integer)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SavedGame(Base):
    __tablename__ = "saved_games"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lottery: Mapped[str] = mapped_column(String(20))
    numbers: Mapped[list[int]] = mapped_column(JSON)
    extras: Mapped[list[int] | None] = mapped_column(JSON)
    strategy: Mapped[str] = mapped_column(String(40))
    label: Mapped[str | None] = mapped_column(String(120))
    generation_run_id: Mapped[int | None] = mapped_column(ForeignKey("generation_runs.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lottery: Mapped[str] = mapped_column(String(20), index=True)
    params: Mapped[dict] = mapped_column(JSON)
    data_until_contest: Mapped[int | None] = mapped_column(Integer)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AnalysisLog(Base):
    """Rastreabilidade de toda resposta/relatório produzido pelo LotoMind Intelligence."""
    __tablename__ = "analysis_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(30))     # question|report
    lottery: Mapped[str | None] = mapped_column(String(20))
    input: Mapped[str] = mapped_column(Text)
    intent: Mapped[str | None] = mapped_column(String(60))
    data_until_contest: Mapped[int | None] = mapped_column(Integer)
    output: Mapped[dict] = mapped_column(JSON)
