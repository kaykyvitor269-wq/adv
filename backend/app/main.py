from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.routes import router
from .core.config import settings
from .core.db import init_db
from .core.logging import setup_logging

log = logging.getLogger("lotomind.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(settings.log_level)
    init_db()
    if settings.jwt_secret == "dev-only-insecure-secret-change-me-in-production":
        log.warning("JWT_SECRET padrão em uso — defina um segredo forte em produção.")
    sch = None
    if settings.scheduler_enabled:
        from .scheduler import start_background
        sch = start_background()
    yield
    if sch:
        sch.shutdown(wait=False)


app = FastAPI(title="LotoMind AI", version="1.0.0", lifespan=lifespan,
              description="Plataforma de inteligência estatística para loterias brasileiras (dados oficiais Caixa).")
app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_credentials=True,
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["*"])


@app.middleware("http")
async def access_log(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    t0 = time.perf_counter()
    try:
        resp = await call_next(request)
    except Exception:
        log.exception("erro não tratado", extra={"ctx": {"rid": rid, "path": request.url.path}})
        return JSONResponse({"detail": "Erro interno.", "request_id": rid}, status_code=500)
    ms = (time.perf_counter() - t0) * 1000
    resp.headers["x-request-id"] = rid
    resp.headers["x-content-type-options"] = "nosniff"
    resp.headers["referrer-policy"] = "same-origin"
    log.info("req", extra={"ctx": {"rid": rid, "method": request.method, "path": request.url.path,
                                   "status": resp.status_code, "ms": round(ms, 1)}})
    return resp


app.include_router(router)
