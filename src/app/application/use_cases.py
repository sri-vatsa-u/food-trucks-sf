"""Use cases: the operations the service offers, written against ports only."""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime

from app.application.ports import (
    EventPublisher,
    FoodTruckRepository,
    FoodTruckSource,
    SourceUnavailable,
)
from app.domain.events import CatalogRefreshFailed, FoodTruckCatalogRefreshed

logger = logging.getLogger(__name__)

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


class RefreshCatalog:
    """Load the latest catalog from the source and swap it in.

    On failure the previous catalog stays in place (stale data beats no data) and a
    `CatalogRefreshFailed` event is published so the rest of the system can react.
    """

    def __init__(
        self,
        source: FoodTruckSource,
        repository: FoodTruckRepository,
        publisher: EventPublisher,
        clock: Clock = utc_now,
    ) -> None:
        self._source = source
        self._repository = repository
        self._publisher = publisher
        self._clock = clock

    async def execute(self) -> bool:
        started = time.perf_counter()
        try:
            snapshot = await self._source.fetch_snapshot()
            if not snapshot.trucks:
                raise SourceUnavailable("source returned no usable food trucks")
        except SourceUnavailable as exc:
            self._publisher.publish(
                CatalogRefreshFailed(
                    reason=str(exc),
                    failed_at=self._clock(),
                    serving_stale_data=self._repository.is_loaded,
                )
            )
            return False

        self._repository.replace_all(snapshot.trucks)
        self._publisher.publish(
            FoodTruckCatalogRefreshed(
                total=snapshot.total,
                valid=len(snapshot.trucks),
                skipped=snapshot.skipped,
                skip_reasons=dict(snapshot.skip_reasons),
                refreshed_at=self._clock(),
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
            )
        )
        return True
