"""Domain model: value objects and entities in the language of the problem."""

import math
from dataclasses import dataclass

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
