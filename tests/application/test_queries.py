import math

import pytest

from app.application.use_cases import (
    OUTSIDE_COVERAGE_MESSAGE,
    FindNearbyTrucks,
    GetTruckById,
    NearbyQuery,
    QueryLimits,
    SummarizeNearbyFoodTypes,
)
from app.domain.errors import (
    CatalogNotReady,
    InvalidCoordinates,
    InvalidLimit,
    InvalidRadius,
    TruckNotFound,
    UnknownCategory,
)
from app.domain.model import SAN_FRANCISCO, GeoPoint, PermitStatus
from fakes import FakeRepository, make_truck

FERRY_BUILDING = GeoPoint(37.7955, -122.3937)
METERS_PER_DEGREE_LAT = 111_195
LIMITS = QueryLimits(min_radius_m=50, max_radius_m=5000, max_limit=200)
CATEGORIES = ["Mexican & Latin", "Asian", "Coffee, Tea & Drinks", "Other"]


def north_of(point: GeoPoint, meters: float) -> GeoPoint:
    return GeoPoint(point.lat + meters / METERS_PER_DEGREE_LAT, point.lng)


def query(radius_m: float = 800, include_inactive: bool = False, at: GeoPoint = FERRY_BUILDING):
    return NearbyQuery(at.lat, at.lng, radius_m, include_inactive)


def find(trucks, **kwargs):
    return FindNearbyTrucks(FakeRepository(trucks), LIMITS, CATEGORIES).execute(
        kwargs.pop("q", query()), limit=kwargs.pop("limit", 50), **kwargs
    )


def summarize(trucks, q=None):
    return SummarizeNearbyFoodTypes(FakeRepository(trucks), LIMITS).execute(q or query())


class TestFindNearbyTrucks:
    def test_returns_trucks_within_radius_sorted_by_distance(self):
        trucks = [
            make_truck("far", location=north_of(FERRY_BUILDING, 600)),
            make_truck("near", location=north_of(FERRY_BUILDING, 100)),
            make_truck("outside", location=north_of(FERRY_BUILDING, 900)),
        ]

        result = find(trucks)

        assert [m.truck.id for m in result.trucks] == ["near", "far"]
        assert result.trucks[0].distance_m == pytest.approx(100, abs=1)
        assert result.total_matches == 2

    def test_excludes_inactive_trucks_by_default(self):
        trucks = [
            make_truck("active", status=PermitStatus.APPROVED),
            make_truck("expired", status=PermitStatus.EXPIRED),
            make_truck("suspended", status=PermitStatus.SUSPEND),
        ]

        assert [m.truck.id for m in find(trucks).trucks] == ["active"]

    def test_include_inactive_returns_every_status(self):
        trucks = [
            make_truck("active", status=PermitStatus.ISSUED),
            make_truck("expired", status=PermitStatus.EXPIRED),
        ]

        result = find(trucks, q=query(include_inactive=True))

        assert {m.truck.id for m in result.trucks} == {"active", "expired"}

    def test_limit_truncates_results_but_total_matches_counts_all(self):
        trucks = [make_truck(str(i), location=north_of(FERRY_BUILDING, i * 10)) for i in range(5)]

        result = find(trucks, limit=2)

        assert [m.truck.id for m in result.trucks] == ["0", "1"]
        assert result.total_matches == 5

    def test_category_filter_is_case_insensitive(self):
        trucks = [
            make_truck("taco"),
            make_truck("coffee", categories=frozenset({"Coffee, Tea & Drinks"})),
        ]

        result = find(trucks, category="  coffee, TEA & drinks ")

        assert [m.truck.id for m in result.trucks] == ["coffee"]

    def test_blank_category_means_no_filter(self):
        assert find([make_truck("1")], category=" ").total_matches == 1

    def test_unknown_category_lists_the_valid_ones(self):
        with pytest.raises(UnknownCategory) as excinfo:
            find([make_truck("1")], category="Martian")

        assert "Mexican & Latin" in str(excinfo.value)

    @pytest.mark.parametrize("radius", [49, 5001, math.nan, math.inf])
    def test_radius_outside_limits_is_rejected(self, radius):
        with pytest.raises(InvalidRadius):
            find([make_truck("1")], q=query(radius_m=radius))

    @pytest.mark.parametrize("limit", [0, -1, 201])
    def test_limit_outside_bounds_is_rejected(self, limit):
        with pytest.raises(InvalidLimit):
            find([make_truck("1")], limit=limit)

    def test_invalid_coordinates_are_rejected(self):
        with pytest.raises(InvalidCoordinates):
            find([make_truck("1")], q=NearbyQuery(91, 0, 800))

    def test_not_loaded_catalog_raises_catalog_not_ready(self):
        with pytest.raises(CatalogNotReady):
            find(None)

    def test_location_in_san_francisco_is_within_coverage(self):
        result = find([make_truck("1")])

        assert result.within_coverage is True
        assert result.coverage_message is None

    def test_location_outside_san_francisco_is_flagged(self):
        result = find([make_truck("1")], q=query(at=GeoPoint(12.9716, 77.5946)))

        assert result.within_coverage is False
        assert result.coverage_message == OUTSIDE_COVERAGE_MESSAGE
        assert result.trucks == []


class TestSummarizeNearbyFoodTypes:
    def test_counts_vendors_by_permit_and_locations_separately(self):
        trucks = [
            make_truck("a1", permit="P-A"),
            make_truck("a2", permit="P-A", location=north_of(FERRY_BUILDING, 50)),
            make_truck("b1", permit="P-B"),
            make_truck("c1", permit="P-C", categories=frozenset({"Asian"})),
        ]

        result = summarize(trucks)

        counts = {(c.category, c.vendor_count, c.location_count) for c in result.food_types}
        assert counts == {("Mexican & Latin", 2, 3), ("Asian", 1, 1)}
        assert result.total_vendors == 3
        assert result.total_locations == 4

    def test_a_truck_in_several_categories_counts_in_each(self):
        truck = make_truck("1", categories=frozenset({"Asian", "Mexican & Latin"}))

        result = summarize([truck])

        assert {c.category for c in result.food_types} == {"Asian", "Mexican & Latin"}
        assert result.total_vendors == 1

    def test_blank_permit_falls_back_to_the_truck_id(self):
        trucks = [make_truck("1", permit=""), make_truck("2", permit="")]

        result = summarize(trucks)

        assert result.food_types[0].vendor_count == 2

    def test_sorted_by_vendors_then_locations_then_name(self):
        trucks = [
            make_truck("1", permit="P1", categories=frozenset({"Asian", "Coffee, Tea & Drinks"})),
            make_truck("2", permit="P1", categories=frozenset({"Asian"})),
            make_truck("3", permit="P2", categories=frozenset({"Mexican & Latin"})),
            make_truck("4", permit="P3", categories=frozenset({"Mexican & Latin"})),
        ]

        result = summarize(trucks)

        assert [c.category for c in result.food_types] == [
            "Mexican & Latin",
            "Asian",
            "Coffee, Tea & Drinks",
        ]

    def test_excludes_inactive_unless_requested(self):
        trucks = [make_truck("1", status=PermitStatus.EXPIRED)]

        assert summarize(trucks).food_types == []
        assert summarize(trucks, query(include_inactive=True)).total_locations == 1

    def test_nothing_nearby_returns_empty_summary(self):
        result = summarize([make_truck("1", location=north_of(FERRY_BUILDING, 2000))])

        assert result.food_types == []
        assert result.total_vendors == 0
        assert result.within_coverage is True

    def test_not_loaded_catalog_raises_catalog_not_ready(self):
        with pytest.raises(CatalogNotReady):
            summarize(None)

    def test_radius_is_validated(self):
        with pytest.raises(InvalidRadius):
            summarize([make_truck("1")], query(radius_m=10))


class TestGetTruckById:
    def test_returns_the_truck(self):
        assert GetTruckById(FakeRepository([make_truck("42")])).execute("42").id == "42"

    def test_unknown_id_raises_truck_not_found(self):
        with pytest.raises(TruckNotFound):
            GetTruckById(FakeRepository([make_truck("42")])).execute("7")

    def test_not_loaded_catalog_raises_catalog_not_ready(self):
        with pytest.raises(CatalogNotReady):
            GetTruckById(FakeRepository()).execute("42")


class TestSanFranciscoBoundingBox:
    @pytest.mark.parametrize(
        ("point", "expected"),
        [
            (FERRY_BUILDING, True),
            (GeoPoint(37.7694, -122.4862), True),
            (GeoPoint(37.8044, -122.2712), False),
            (GeoPoint(37.3382, -121.8863), False),
        ],
        ids=["ferry-building", "golden-gate-park", "oakland", "san-jose"],
    )
    def test_contains(self, point, expected):
        assert SAN_FRANCISCO.contains(point) is expected
