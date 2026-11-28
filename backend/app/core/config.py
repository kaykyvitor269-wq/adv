"""Configuração central (12-factor: tudo via variáveis de ambiente)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


ON_VERCEL = bool(os.getenv("VERCEL"))


def _database_url() -> str:
    """Lê DATABASE_URL e normaliza para o driver instalado (psycopg 3).

    Provedores de Postgres (ex.: integrações do Marketplace da Vercel) entregam URLs como
    "postgres://..." ou "postgresql://...". O SQLAlchemy precisa de "postgresql+psycopg://".
    """
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        if ON_VERCEL:
            raise RuntimeError("DATABASE_URL não definida. Na Vercel o sistema de arquivos é somente leitura: "
                               "configure um PostgreSQL e a variável DATABASE_URL no projeto.")
        return "sqlite:///./lotomind.db"
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=_database_url)
    caixa_base_url: str = field(
        default_factory=lambda: os.getenv("CAIXA_BASE_URL", "https://servicebus2.caixa.gov.br/portaldeloterias/api")
    )
    http_timeout: float = field(default_factory=lambda: float(os.getenv("HTTP_TIMEOUT", "20")))
    http_max_retries: int = field(default_factory=lambda: int(os.getenv("HTTP_MAX_RETRIES", "5")))
    import_concurrency: int = field(default_factory=lambda: int(os.getenv("IMPORT_CONCURRENCY", "6")))
    # Em funções serverless (Vercel) não há processo contínuo para o agendador: desligado por padrão.
    scheduler_enabled: bool = field(default_factory=lambda: _bool("SCHEDULER_ENABLED", not ON_VERCEL))
    # Resultados costumam ser publicados após 20h (horário de Brasília). O job roda a cada N minutos.
    sync_interval_minutes: int = field(default_factory=lambda: int(os.getenv("SYNC_INTERVAL_MINUTES", "30")))
    jwt_secret: str = field(default_factory=lambda: os.getenv("JWT_SECRET", "dev-only-insecure-secret-change-me-in-production"))
    admin_token: str = field(default_factory=lambda: os.getenv("ADMIN_TOKEN", ""))
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip())
    )
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
    max_simulations: int = field(default_factory=lambda: int(os.getenv("MAX_SIMULATIONS", "2000000")))


settings = Settings()
