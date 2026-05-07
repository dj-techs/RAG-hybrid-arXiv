"""FastAPI entry point.

Wires middleware, routers, OpenTelemetry, lifespan-managed resources.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.errors import register_exception_handlers
from api.middleware.ratelimit import RateLimitMiddleware
from api.middleware.request_id import RequestIDMiddleware
from api.routers import admin, eval as eval_router, feedback, health, ingest, query
from ragcore.db.session import dispose_engine, get_engine
from ragcore.logging import configure_logging, get_logger
from ragcore.settings import get_settings

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(level=settings.api_log_level, json_logs=settings.is_prod)
    log.info("api.starting", env=settings.api_env, version=app.version)

    # Warm the engine pool so the first request isn't slow.
    engine = get_engine()
    async with engine.connect() as conn:
        await conn.execute(__import__("sqlalchemy").text("SELECT 1"))
    log.info("api.db_ready")

    try:
        yield
    finally:
        log.info("api.stopping")
        await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="rag-prod",
        version="0.1.0",
        description="Production-grade RAG over arXiv ML/AI papers.",
        lifespan=lifespan,
        docs_url="/docs" if not settings.is_prod else None,
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(RateLimitMiddleware)

    register_exception_handlers(app)

    # Routers
    app.include_router(health.router)
    app.include_router(query.router)
    app.include_router(ingest.router)
    app.include_router(eval_router.router)
    app.include_router(feedback.router)
    app.include_router(admin.router)

    # Optional OpenTelemetry instrumentation. We import lazily so dev installs without
    # opentelemetry still work.
    if settings.otel_exporter_otlp_endpoint:
        try:
            from opentelemetry.instrumentation.asyncpg import AsyncPGInstrumentor
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
            from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

            FastAPIInstrumentor.instrument_app(app)
            AsyncPGInstrumentor().instrument()
            HTTPXClientInstrumentor().instrument()
            log.info("otel.enabled", endpoint=settings.otel_exporter_otlp_endpoint)
        except Exception as e:  # pragma: no cover
            log.warning("otel.init_failed", error=str(e))

    return app


app = create_app()
