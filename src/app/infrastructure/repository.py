"""In-memory implementation of the `FoodTruckRepository` port.

The dataset is about 500 rows, so it fits comfortably in memory and a linear scan per
query takes well under a millisecond. A database or spatial index would add operational
cost without a measurable benefit at this size.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from app.domain.model import FoodTruck


@dataclass(frozen=True)
class _Snapshot:
    trucks: tuple[FoodTruck, ...] = ()
    by_id: dict[str, FoodTruck] = field(default_factory=dict)


class InMemoryFoodTruckRepository:
    def __init__(self) -> None:
        self._snapshot: _Snapshot | None = None

    @property
    def is_loaded(self) -> bool:
        return self._snapshot is not None

    def replace_all(self, trucks: Sequence[FoodTruck]) -> None:
        # Build the new snapshot fully, then swap it in with a single assignment, so a
        # concurrent reader sees either the old catalog or the new one, never a mix.
        trucks = tuple(trucks)
        self._snapshot = _Snapshot(trucks=trucks, by_id={truck.id: truck for truck in trucks})

    def all(self) -> Sequence[FoodTruck]:
        return self._snapshot.trucks if self._snapshot else ()

    def get(self, truck_id: str) -> FoodTruck | None:
        return self._snapshot.by_id.get(truck_id) if self._snapshot else None
