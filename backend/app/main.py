"""FastAPI application factory.

Run with:  uvicorn app.main:create_app --factory --reload
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import health, repos, reviews, webhooks
from app.config import Settings, get_settings
from app.container import Container
from app.errors import AppError
from app.logging_config import configure_logging

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    container = container or Container.build(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        recovered = container.reviews.fail_incomplete()
        if recovered:
            log.warning("Marked %d interrupted review(s) as failed", recovered)
        if container.anthropic_client is None:
            log.warning("ANTHROPIC_API_KEY not set — creating reviews will return 503")
        yield
        container.github.close()

    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = (time.perf_counter() - start) * 1000
        response.headers["X-Request-ID"] = request_id
        if not request.url.path.endswith("/health"):
            log.info("%s %s -> %d (%.0f ms) [%s]", request.method, request.url.path, response.status_code, elapsed, request_id)
        return response

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": exc.code, "message": exc.message}})

    for module in (health, reviews, repos, webhooks):
        app.include_router(module.router)
    return app
