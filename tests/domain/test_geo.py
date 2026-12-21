import math

import pytest

from app.domain.errors import InvalidCoordinates, InvalidRadius
from app.domain.model import GeoPoint, SearchArea

FERRY_BUILDING = GeoPoint(37.7955, -122.3937)
CITY_HALL = GeoPoint(37.7793, -122.4193)


@pytest.mark.parametrize(
    ("lat", "lng"),
    [(90.1, 0), (-90.1, 0), (0, 180.1), (0, -180.1), (math.nan, 0), (0, math.inf)],
)
def test_geopoint_rejects_out_of_range_values(lat, lng):
    with pytest.raises(InvalidCoordinates):
        GeoPoint(lat, lng)


def test_geopoint_accepts_boundaries():
    assert GeoPoint(90, 180) == GeoPoint(90.0, 180.0)
    assert GeoPoint(-90, -180).lat == -90


def test_geopoint_is_immutable():
    with pytest.raises(AttributeError):
        FERRY_BUILDING.lat = 0  # type: ignore[misc]


def test_one_degree_of_longitude_at_the_equator():
    assert GeoPoint(0, 0).distance_to(GeoPoint(0, 1)) == pytest.approx(111_195, abs=1)


def test_distance_between_known_san_francisco_landmarks():
    assert FERRY_BUILDING.distance_to(CITY_HALL) == pytest.approx(2_880, rel=0.02)


def test_distance_is_symmetric_and_zero_to_itself():
    assert FERRY_BUILDING.distance_to(CITY_HALL) == pytest.approx(
        CITY_HALL.distance_to(FERRY_BUILDING)
    )
    assert FERRY_BUILDING.distance_to(FERRY_BUILDING) == 0


@pytest.mark.parametrize("radius", [0, -1, math.nan, math.inf])
def test_search_area_rejects_invalid_radius(radius):
    with pytest.raises(InvalidRadius):
        SearchArea(FERRY_BUILDING, radius)


def test_search_area_contains_points_inside_and_on_the_boundary():
    distance = FERRY_BUILDING.distance_to(CITY_HALL)

    assert SearchArea(FERRY_BUILDING, distance).contains(CITY_HALL)
    assert SearchArea(FERRY_BUILDING, distance + 1).contains(CITY_HALL)
    assert not SearchArea(FERRY_BUILDING, distance - 1).contains(CITY_HALL)
