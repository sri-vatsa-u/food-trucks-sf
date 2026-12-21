"""Reactions to catalog refresh events. Each handler has exactly one responsibility."""

import logging
from typing import Literal

from app.domain.events import CatalogRefreshFailed, FoodTruckCatalogRefreshed

logger = logging.getLogger(__name__)

UpstreamStatus = Literal["starting", "ok", "degraded", "unavailable"]


class ReadinessTracker:
    """Marks the service ready once the first catalog has been loaded."""

    def __init__(self) -> None:
        self._ready = False

    @property
    def is_ready(self) -> bool:
        return self._ready

    def mark_ready(self) -> None:
        self._ready = True

    def on_catalog_refreshed(self, event: FoodTruckCatalogRefreshed) -> None:
        self.mark_ready()


class DataQualityLogger:
    """Logs every refresh outcome, warning when an unusual share of rows was unusable."""

    def __init__(self, warn_skipped_ratio: float = 0.10) -> None:
        self._warn_skipped_ratio = warn_skipped_ratio

    def on_catalog_refreshed(self, event: FoodTruckCatalogRefreshed) -> None:
        ratio = event.skipped / event.total if event.total else 0.0
        level = logging.WARNING if ratio > self._warn_skipped_ratio else logging.INFO
        logger.log(
            level,
            "catalog refreshed",
            extra={
                "total": event.total,
                "valid": event.valid,
                "skipped": event.skipped,
                "skipped_ratio": round(ratio, 3),
                "skip_reasons": dict(event.skip_reasons),
                "duration_ms": event.duration_ms,
            },
        )

    def on_refresh_failed(self, event: CatalogRefreshFailed) -> None:
        logger.error(
            "catalog refresh failed",
            extra={"reason": event.reason, "serving_stale_data": event.serving_stale_data},
        )


class MetaRecorder:
    """Remembers refresh history for the `/meta` endpoint."""

    def __init__(self) -> None:
        self.last_success: FoodTruckCatalogRefreshed | None = None
        self.last_failure: CatalogRefreshFailed | None = None
        self.consecutive_failures = 0

    def on_catalog_refreshed(self, event: FoodTruckCatalogRefreshed) -> None:
        self.last_success = event
        self.consecutive_failures = 0

    def on_refresh_failed(self, event: CatalogRefreshFailed) -> None:
        self.last_failure = event
        self.consecutive_failures += 1

    @property
    def upstream_status(self) -> UpstreamStatus:
        if self.last_success is None:
            return "unavailable" if self.last_failure else "starting"
        return "degraded" if self.consecutive_failures else "ok"
