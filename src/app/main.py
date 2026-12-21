"""Composition root: builds the FastAPI app and wires its dependencies together."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __doc__ as app_description
from app.api import health
from app.api.errors import register_error_handlers
from app.api.middleware import RequestContextMiddleware
from app.application.event_handlers import ReadinessTracker
from app.config import Settings, get_settings
from app.logging_config import configure_logging

logger = logging.getLogger(__name__)


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("application starting", extra={"app_env": settings.app_env})
        yield
        logger.info("application stopped")

    app = FastAPI(
        title="Food Trucks SF",
        description=app_description,
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.readiness = ReadinessTracker()

    register_error_handlers(app)
    # Added before CORS so CORS is outermost and its headers also reach error responses.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_methods=["GET"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    return app


def build_default_app() -> FastAPI:
    """Entry point used by uvicorn: settings from the environment, JSON logs to stdout."""
    settings = get_settings()
    configure_logging(settings.log_level)
    return create_app(settings)


app = build_default_app()
