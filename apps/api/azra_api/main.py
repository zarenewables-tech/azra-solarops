"""FastAPI application factory.

Run locally:  uv run uvicorn azra_api.main:app --reload --app-dir apps/api
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis import Redis

from azra_api import __version__
from azra_api.api.v1 import router as v1_router
from azra_api.core.config import Settings, get_settings
from azra_api.core.email import Mailer
from azra_api.core.logging import configure_logging
from azra_api.core.middleware import REQUEST_ID_HEADER, install_middleware
from azra_api.core.ratelimit import RateLimiter
from azra_api.db.session import build_engine, build_session_factory
from azra_api.files.storage import LocalFileStorage


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.db_engine = build_engine(settings)
        app.state.redis = Redis.from_url(
            settings.redis_url.get_secret_value(),
            socket_connect_timeout=settings.health_check_timeout_seconds,
            socket_timeout=settings.health_check_timeout_seconds,
        )
        app.state.session_factory = build_session_factory(app.state.db_engine)
        app.state.rate_limiter = RateLimiter(app.state.redis)
        try:
            yield
        finally:
            app.state.redis.close()
            app.state.db_engine.dispose()

    docs = settings.enable_api_docs
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs" if docs else None,
        redoc_url="/api/redoc" if docs else None,
        openapi_url="/api/openapi.json" if docs else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            REQUEST_ID_HEADER,
            "Idempotency-Key",
            "X-CSRF-Token",
        ],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.state.settings = settings
    app.state.mailer = Mailer(settings)
    app.state.file_storage = LocalFileStorage(settings.file_storage_path)
    install_middleware(app)
    app.include_router(v1_router)
    return app


app = create_app()
