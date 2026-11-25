"""Configuração central (12-factor: tudo via variáveis de ambiente)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./lotomind.db"))
    caixa_base_url: str = field(
        default_factory=lambda: os.getenv("CAIXA_BASE_URL", "https://servicebus2.caixa.gov.br/portaldeloterias/api")
    )
    http_timeout: float = field(default_factory=lambda: float(os.getenv("HTTP_TIMEOUT", "20")))
    http_max_retries: int = field(default_factory=lambda: int(os.getenv("HTTP_MAX_RETRIES", "5")))
    import_concurrency: int = field(default_factory=lambda: int(os.getenv("IMPORT_CONCURRENCY", "6")))
    scheduler_enabled: bool = field(default_factory=lambda: _bool("SCHEDULER_ENABLED", True))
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
