from __future__ import annotations

import threading
import time
from collections import defaultdict

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.db import get_session
from ..core.security import decode_token
from ..models import User


def db() -> Session:
    yield from get_session()


def current_user(authorization: str | None = Header(default=None), s: Session = Depends(db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Autenticação necessária.")
    uid = decode_token(authorization.split(" ", 1)[1])
    user = s.get(User, uid) if uid else None
    if not user:
        raise HTTPException(401, "Token inválido ou expirado.")
    return user


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    if not settings.admin_token or x_admin_token != settings.admin_token:
        raise HTTPException(403, "Operação restrita (ADMIN_TOKEN).")


class RateLimiter:
    """Janela deslizante simples por IP para endpoints de cálculo pesado."""
    def __init__(self, limit: int, per_seconds: float):
        self.limit, self.per = limit, per_seconds
        self.hits: dict[str, list[float]] = defaultdict(list)
        self.lock = threading.Lock()

    def __call__(self, request: Request) -> None:
        ip = request.client.host if request.client else "?"
        now = time.monotonic()
        with self.lock:
            h = [t for t in self.hits[ip] if now - t < self.per]
            if len(h) >= self.limit:
                raise HTTPException(429, "Muitas requisições. Aguarde alguns segundos.")
            h.append(now)
            self.hits[ip] = h


heavy_limit = RateLimiter(limit=20, per_seconds=60)
