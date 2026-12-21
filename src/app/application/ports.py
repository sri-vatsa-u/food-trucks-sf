"""Ports: the interfaces the application layer needs from the outside world.

Use cases depend only on these protocols. Infrastructure provides the implementations
(DataSF over HTTP, an in-memory repository, an in-memory event bus), and tests provide
simple fakes, so no use case ever imports httpx or FastAPI.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from app.domain.model import FoodTruck


class SourceUnavailable(Exception):
    """The upstream source could not provide a usable catalog right now."""


@dataclass(frozen=True)
class CatalogSnapshot:
    """Everything one fetch from the source produced: usable trucks plus skip statistics."""

    trucks: list[FoodTruck]
    skip_reasons: Counter[str] = field(default_factory=Counter)

    @property
    def skipped(self) -> int:
        return sum(self.skip_reasons.values())

    @property
    def total(self) -> int:
        return len(self.trucks) + self.skipped


class FoodTruckSource(Protocol):
    async def fetch_snapshot(self) -> CatalogSnapshot:
        """Fetch the full catalog. Raises `SourceUnavailable` on failure."""
        ...


class FoodTruckRepository(Protocol):
    @property
    def is_loaded(self) -> bool: ...

    def replace_all(self, trucks: Sequence[FoodTruck]) -> None: ...

    def all(self) -> Sequence[FoodTruck]: ...

    def get(self, truck_id: str) -> FoodTruck | None: ...


class EventPublisher(Protocol):
    def publish(self, event: object) -> None: ...
