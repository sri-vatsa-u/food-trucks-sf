"""Hand-written test doubles for the application ports. Shared by several test modules."""

import asyncio
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime

from app.application.ports import CatalogSnapshot, SourceUnavailable
from app.domain.model import FoodTruck, GeoPoint, PermitStatus

FIXED_NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def make_truck(truck_id: str = "1", **overrides) -> FoodTruck:
    defaults = {
        "id": truck_id,
        "permit": f"PERMIT-{truck_id}",
        "applicant": f"Vendor {truck_id}",
        "facility_type": "Truck",
        "status": PermitStatus.REQUESTED,
        "location": GeoPoint(37.7955, -122.3937),
        "food_items": "Tacos",
        "categories": frozenset({"Mexican & Latin"}),
    }
    return replace(FoodTruck(**defaults), **overrides) if overrides else FoodTruck(**defaults)


class FakeSource:
    """Returns queued snapshots, or raises queued errors, one per call."""

    def __init__(self, *results: CatalogSnapshot | Exception) -> None:
        self._results = list(results)
        self.calls = 0

    async def fetch_snapshot(self) -> CatalogSnapshot:
        self.calls += 1
        result = self._results.pop(0) if len(self._results) > 1 else self._results[0]
        if isinstance(result, Exception):
            raise result
        return result


class HangingSource:
    """A source whose fetch never completes, to observe the app before its first load."""

    async def fetch_snapshot(self) -> CatalogSnapshot:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


class FakeRepository:
    def __init__(self, trucks: Sequence[FoodTruck] | None = None) -> None:
        self._trucks: list[FoodTruck] | None = list(trucks) if trucks is not None else None

    @property
    def is_loaded(self) -> bool:
        return self._trucks is not None

    def replace_all(self, trucks: Sequence[FoodTruck]) -> None:
        self._trucks = list(trucks)

    def all(self) -> Sequence[FoodTruck]:
        return list(self._trucks or [])

    def get(self, truck_id: str) -> FoodTruck | None:
        return next((t for t in self._trucks or [] if t.id == truck_id), None)


class RecordingPublisher:
    def __init__(self) -> None:
        self.events: list[object] = []

    def publish(self, event: object) -> None:
        self.events.append(event)


def snapshot(*trucks: FoodTruck, **skip_reasons: int) -> CatalogSnapshot:
    return CatalogSnapshot(trucks=list(trucks), skip_reasons=Counter(skip_reasons))


__all__ = [
    "FIXED_NOW",
    "FakeRepository",
    "FakeSource",
    "HangingSource",
    "RecordingPublisher",
    "SourceUnavailable",
    "make_truck",
    "snapshot",
]
