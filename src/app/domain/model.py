"""Domain model: value objects and entities in the language of the problem."""

import math
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from app.domain.errors import InvalidCoordinates, InvalidRadius

EARTH_MEAN_RADIUS_M = 6_371_008.8


@dataclass(frozen=True, slots=True)
class GeoPoint:
    """A WGS84 coordinate. Immutable and always valid once constructed."""

    lat: float
    lng: float

    def __post_init__(self) -> None:
        if not (math.isfinite(self.lat) and -90.0 <= self.lat <= 90.0):
            raise InvalidCoordinates(f"lat must be between -90 and 90, got {self.lat}")
        if not (math.isfinite(self.lng) and -180.0 <= self.lng <= 180.0):
            raise InvalidCoordinates(f"lng must be between -180 and 180, got {self.lng}")

    def distance_to(self, other: "GeoPoint") -> float:
        """Great-circle (haversine) distance in metres, assuming a spherical Earth.

        Accurate to well under 0.5% at city scale, which is plenty for "trucks near me".
        """
        lat1, lat2 = math.radians(self.lat), math.radians(other.lat)
        d_lat = lat2 - lat1
        d_lng = math.radians(other.lng - self.lng)
        h = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2) ** 2
        return 2 * EARTH_MEAN_RADIUS_M * math.asin(math.sqrt(h))


@dataclass(frozen=True, slots=True)
class SearchArea:
    """A circle on the map: everything within `radius_m` metres of `center`."""

    center: GeoPoint
    radius_m: float

    def __post_init__(self) -> None:
        if not (math.isfinite(self.radius_m) and self.radius_m > 0):
            raise InvalidRadius(f"radius_m must be a positive number, got {self.radius_m}")

    def contains(self, point: GeoPoint) -> bool:
        return self.center.distance_to(point) <= self.radius_m


@dataclass(frozen=True, slots=True)
class BoundingBox:
    """A latitude/longitude rectangle, used to describe the area the dataset covers."""

    min_lat: float
    max_lat: float
    min_lng: float
    max_lng: float

    def contains(self, point: GeoPoint) -> bool:
        return (
            self.min_lat <= point.lat <= self.max_lat and self.min_lng <= point.lng <= self.max_lng
        )


SAN_FRANCISCO = BoundingBox(min_lat=37.60, max_lat=37.90, min_lng=-123.20, max_lng=-122.30)


class PermitStatus(StrEnum):
    """Lifecycle state of a mobile food facility permit, as published by DataSF."""

    APPROVED = "APPROVED"
    ISSUED = "ISSUED"
    REQUESTED = "REQUESTED"
    EXPIRED = "EXPIRED"
    SUSPEND = "SUSPEND"
    UNKNOWN = "UNKNOWN"

    @property
    def is_operational(self) -> bool:
        """Whether a truck with this status may plausibly be found trading today.

        REQUESTED is included on purpose: only a handful of permits are APPROVED at any
        time, and most active vendors are mid-renewal.
        """
        return self in _OPERATIONAL_STATUSES


_OPERATIONAL_STATUSES = frozenset(
    {PermitStatus.APPROVED, PermitStatus.ISSUED, PermitStatus.REQUESTED}
)


@dataclass(frozen=True, slots=True, eq=False)
class FoodTruck:
    """One permitted vending location (a truck or push cart at one spot).

    Identity is `id` (DataSF `objectid`), not `permit`: a single permit can cover many
    street locations, so the same permit appears on several FoodTruck entities.
    """

    id: str
    permit: str
    applicant: str
    facility_type: str
    status: PermitStatus
    location: GeoPoint
    food_items: str = ""
    address: str = ""
    location_description: str = ""
    expiration_date: date | None = None
    schedule_url: str | None = None
    categories: frozenset[str] = field(default_factory=frozenset)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, FoodTruck) and other.id == self.id

    def __hash__(self) -> int:
        return hash(self.id)

    @property
    def is_operational(self) -> bool:
        return self.status.is_operational
