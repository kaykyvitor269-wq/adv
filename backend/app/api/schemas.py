from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field, field_validator

from ..lotteries.rules import LOTTERIES

STRATS = ["uniforme", "historica", "par_impar", "faixas", "diversificacao", "cobertura", "hibrida"]


class _L(BaseModel):
    lottery: str

    @field_validator("lottery")
    @classmethod
    def _v(cls, v: str) -> str:
        if v not in LOTTERIES:
            raise ValueError(f"Modalidade inválida. Opções: {', '.join(LOTTERIES)}")
        return v


class GenerateIn(_L):
    strategy: str = Field("hibrida", pattern="^(" + "|".join(STRATS) + ")$")
    n_games: int | None = Field(None, ge=1, le=500)
    numbers_per_game: int | None = Field(None, ge=5, le=50)
    budget: float | None = Field(None, gt=0, le=1_000_000)
    diversification: float = Field(0.5, ge=0, le=1)
    extras_per_game: int = Field(0, ge=0, le=6)
    seed: int | None = Field(None, ge=0, le=2**31 - 1)
    simulations: int = Field(100_000, ge=1_000, le=1_000_000)


class BacktestIn(_L):
    strategies: list[str] = Field(default_factory=lambda: ["historica", "hibrida", "cobertura", "diversificacao"])
    n_games: int = Field(10, ge=1, le=50)
    numbers_per_game: int | None = Field(None, ge=5, le=50)
    test_contests: int = Field(100, ge=10, le=500)
    train_window: int | None = Field(None, ge=10, le=10000)
    repetitions: int = Field(2, ge=1, le=10)
    diversification: float = Field(0.5, ge=0, le=1)
    seed: int = Field(12345, ge=0, le=2**31 - 1)

    @field_validator("strategies")
    @classmethod
    def _s(cls, v: list[str]) -> list[str]:
        bad = [s for s in v if s not in STRATS]
        if bad:
            raise ValueError(f"Estratégias inválidas: {bad}")
        return v


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    lottery: str = "lotofacil"


class AuthIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class GameIn(BaseModel):
    numbers: list[int] = Field(min_length=5, max_length=50)
    extras: list[int] | None = None
    cost: float | None = None


class FavoriteIn(_L):
    numbers: list[int] = Field(min_length=5, max_length=50)
    extras: list[int] | None = Field(None, max_length=6)
    strategy: str = Field("manual", max_length=40)
    label: str | None = Field(None, max_length=120)
    generation_run_id: int | None = None


class PdfIn(_L):
    games: list[GameIn] = Field(min_length=1, max_length=500)
    title: str = Field("Jogos gerados", max_length=120)
    strategy: str | None = None
    seed: int | None = None
