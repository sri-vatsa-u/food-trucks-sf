"""Use cases: the operations the service offers, written against ports only."""

import math
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.application.ports import (
    EventPublisher,
    FoodTruckRepository,
    FoodTruckSource,
    SourceUnavailable,
)
from app.domain.errors import (
    CatalogNotReady,
    InvalidLimit,
    InvalidRadius,
    TruckNotFound,
    UnknownCategory,
)
from app.domain.events import CatalogRefreshFailed, FoodTruckCatalogRefreshed
from app.domain.model import SAN_FRANCISCO, FoodTruck, GeoPoint, SearchArea

Clock = Callable[[], datetime]

OUTSIDE_COVERAGE_MESSAGE = (
    "This location is outside San Francisco. The DataSF dataset only covers San Francisco, "
    "so no food trucks can be found here."
)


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


@dataclass(frozen=True)
class QueryLimits:
    """Bounds on user-supplied query parameters, taken from configuration."""

    min_radius_m: float
    max_radius_m: float
    max_limit: int


@dataclass(frozen=True)
class NearbyQuery:
    lat: float
    lng: float
    radius_m: float
    include_inactive: bool = False


@dataclass(frozen=True)
class NearbyTruck:
    truck: FoodTruck
    distance_m: float


@dataclass(frozen=True)
class NearbyTrucksResult:
    center: GeoPoint
    radius_m: float
    within_coverage: bool
    coverage_message: str | None
    total_matches: int
    trucks: list[NearbyTruck]


@dataclass(frozen=True)
class FoodTypeCount:
    category: str
    vendor_count: int
    location_count: int


@dataclass(frozen=True)
class FoodTypesResult:
    center: GeoPoint
    radius_m: float
    within_coverage: bool
    coverage_message: str | None
    total_vendors: int
    total_locations: int
    food_types: list[FoodTypeCount]


class _NearbySearch:
    """Shared rules for "what is near this point": validation, status filter, distance."""

    def __init__(self, repository: FoodTruckRepository, limits: QueryLimits) -> None:
        self._repository = repository
        self._limits = limits

    def search(self, query: NearbyQuery) -> tuple[SearchArea, list[NearbyTruck]]:
        if not self._repository.is_loaded:
            raise CatalogNotReady()
        center = GeoPoint(query.lat, query.lng)
        area = self._area(center, query.radius_m)
        matches = []
        for truck in self._repository.all():
            if not (query.include_inactive or truck.is_operational):
                continue
            distance = center.distance_to(truck.location)
            if distance <= area.radius_m:
                matches.append(NearbyTruck(truck=truck, distance_m=distance))
        matches.sort(key=lambda match: (match.distance_m, match.truck.id))
        return area, matches

    def _area(self, center: GeoPoint, radius_m: float) -> SearchArea:
        low, high = self._limits.min_radius_m, self._limits.max_radius_m
        if not (math.isfinite(radius_m) and low <= radius_m <= high):
            raise InvalidRadius(f"radius_m must be between {low:g} and {high:g}, got {radius_m:g}")
        return SearchArea(center, radius_m)


def _coverage(center: GeoPoint) -> tuple[bool, str | None]:
    within = SAN_FRANCISCO.contains(center)
    return within, None if within else OUTSIDE_COVERAGE_MESSAGE


def vendor_key(truck: FoodTruck) -> str:
    """One vendor (permit holder) can operate at several locations under one permit."""
    return truck.permit or truck.id


class FindNearbyTrucks:
    """Food trucks within a radius of a point, closest first."""

    def __init__(
        self,
        repository: FoodTruckRepository,
        limits: QueryLimits,
        known_categories: Iterable[str],
    ) -> None:
        self._search = _NearbySearch(repository, limits)
        self._max_limit = limits.max_limit
        self._categories = {name.casefold(): name for name in known_categories}

    def execute(
        self, query: NearbyQuery, *, limit: int, category: str | None = None
    ) -> NearbyTrucksResult:
        if not 1 <= limit <= self._max_limit:
            raise InvalidLimit(f"limit must be between 1 and {self._max_limit}, got {limit}")
        wanted = self._resolve_category(category)
        area, matches = self._search.search(query)
        if wanted is not None:
            matches = [m for m in matches if wanted in m.truck.categories]
        within, message = _coverage(area.center)
        return NearbyTrucksResult(
            center=area.center,
            radius_m=area.radius_m,
            within_coverage=within,
            coverage_message=message,
            total_matches=len(matches),
            trucks=matches[:limit],
        )

    def _resolve_category(self, category: str | None) -> str | None:
        if category is None or not category.strip():
            return None
        try:
            return self._categories[category.strip().casefold()]
        except KeyError:
            raise UnknownCategory(category, self._categories.values()) from None


class SummarizeNearbyFoodTypes:
    """The core question: what types of food can be found near a point, and how much."""

    def __init__(self, repository: FoodTruckRepository, limits: QueryLimits) -> None:
        self._search = _NearbySearch(repository, limits)

    def execute(self, query: NearbyQuery) -> FoodTypesResult:
        area, matches = self._search.search(query)
        vendors: dict[str, set[str]] = defaultdict(set)
        locations: dict[str, int] = defaultdict(int)
        for match in matches:
            for category in match.truck.categories:
                vendors[category].add(vendor_key(match.truck))
                locations[category] += 1

        food_types = sorted(
            (
                FoodTypeCount(category, len(vendors[category]), locations[category])
                for category in vendors
            ),
            key=lambda c: (-c.vendor_count, -c.location_count, c.category),
        )
        within, message = _coverage(area.center)
        return FoodTypesResult(
            center=area.center,
            radius_m=area.radius_m,
            within_coverage=within,
            coverage_message=message,
            total_vendors=len({vendor_key(m.truck) for m in matches}),
            total_locations=len(matches),
            food_types=food_types,
        )


class GetTruckById:
    def __init__(self, repository: FoodTruckRepository) -> None:
        self._repository = repository

    def execute(self, truck_id: str) -> FoodTruck:
        if not self._repository.is_loaded:
            raise CatalogNotReady()
        truck = self._repository.get(truck_id)
        if truck is None:
            raise TruckNotFound(truck_id)
        return truck
