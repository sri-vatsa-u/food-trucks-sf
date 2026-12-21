"""Composition root: builds the FastAPI app and wires its dependencies together.

This is the only module that knows every concrete implementation. Everything else
depends on the ports in `app.application.ports`, so tests can inject a fake source.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import __doc__ as app_description
from app.api import health, routers
from app.api.errors import register_error_handlers
from app.api.middleware import RequestContextMiddleware
from app.application.event_handlers import DataQualityLogger, MetaRecorder, ReadinessTracker
from app.application.ports import FoodTruckSource
from app.application.use_cases import (
    FindNearbyTrucks,
    GetTruckById,
    QueryLimits,
    RefreshCatalog,
    SummarizeNearbyFoodTypes,
)
from app.config import Settings, get_settings
from app.domain.events import CatalogRefreshFailed, FoodTruckCatalogRefreshed
from app.domain.services import FoodCategoryClassifier
from app.infrastructure.category_config import load_category_map
from app.infrastructure.datasf_client import DataSFClient
from app.infrastructure.datasf_source import DataSFFoodTruckSource
from app.infrastructure.event_bus import InMemoryEventBus
from app.infrastructure.refresher import CatalogRefresher
from app.infrastructure.repository import InMemoryFoodTruckRepository
from app.logging_config import configure_logging

logger = logging.getLogger(__name__)


def create_app(settings: Settings, source: FoodTruckSource | None = None) -> FastAPI:
    """Build the app. Pass `source` to replace the live DataSF source (used by tests)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("application starting", extra={"app_env": settings.app_env})
        async with AsyncExitStack() as stack:
            # A broken category file is a deployment error: fail start-up, don't limp on.
            classifier = FoodCategoryClassifier(load_category_map(settings.category_config_path))

            catalog_source = source
            if catalog_source is None:
                http = await stack.enter_async_context(
                    httpx.AsyncClient(timeout=settings.http_timeout_s)
                )
                catalog_source = DataSFFoodTruckSource(DataSFClient(http, settings), classifier)

            refresher = _wire(app, settings, classifier, catalog_source)
            refresher.start()
            stack.push_async_callback(refresher.stop)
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
    app.include_router(routers.router)
    _mount_front_end(app, settings.web_dist_dir)
    return app


def _mount_front_end(app: FastAPI, dist_dir: Path) -> None:
    # Mounted last so every API, probe and docs route takes precedence over static files.
    if not (dist_dir / "index.html").is_file():
        logger.info("front-end not built; serving API only", extra={"web_dist_dir": str(dist_dir)})
        return
    app.mount("/", StaticFiles(directory=dist_dir, html=True), name="web")


def _wire(
    app: FastAPI,
    settings: Settings,
    classifier: FoodCategoryClassifier,
    source: FoodTruckSource,
) -> CatalogRefresher:
    repository = InMemoryFoodTruckRepository()
    readiness: ReadinessTracker = app.state.readiness
    quality = DataQualityLogger()
    meta = MetaRecorder()

    bus = InMemoryEventBus()
    bus.subscribe(FoodTruckCatalogRefreshed, meta.on_catalog_refreshed)
    bus.subscribe(FoodTruckCatalogRefreshed, quality.on_catalog_refreshed)
    bus.subscribe(FoodTruckCatalogRefreshed, readiness.on_catalog_refreshed)
    bus.subscribe(CatalogRefreshFailed, meta.on_refresh_failed)
    bus.subscribe(CatalogRefreshFailed, quality.on_refresh_failed)

    limits = QueryLimits(
        min_radius_m=settings.min_radius_m,
        max_radius_m=settings.max_radius_m,
        max_limit=settings.max_limit,
    )
    app.state.classifier = classifier
    app.state.repository = repository
    app.state.meta_recorder = meta
    app.state.find_nearby_trucks = FindNearbyTrucks(repository, limits, classifier.categories)
    app.state.summarize_food_types = SummarizeNearbyFoodTypes(repository, limits)
    app.state.get_truck_by_id = GetTruckById(repository)

    refresh = RefreshCatalog(source, repository, bus)
    return CatalogRefresher(refresh.execute, settings.refresh_interval_s)


def build_default_app() -> FastAPI:
    """Entry point used by uvicorn: settings from the environment, JSON logs to stdout."""
    settings = get_settings()
    configure_logging(settings.log_level)
    return create_app(settings)


app = build_default_app()
