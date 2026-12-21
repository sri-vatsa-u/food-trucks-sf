import time

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.infrastructure.acl_mapper import map_rows
from app.main import create_app
from fakes import FakeSource, HangingSource, SourceUnavailable

# Financial District: the fixture has four operational locations (three permits) within
# 800 m, plus five EXPIRED or SUSPENDED ones that are hidden by default.
FIDI = {"lat": 37.7900, "lng": -122.4010}
SETTINGS = Settings(_env_file=None, app_env="test")


def wait_until_ready(client: TestClient, timeout_s: float = 3.0) -> None:
    deadline = time.monotonic() + timeout_s
    while client.get("/ready").status_code != 200:
        if time.monotonic() > deadline:
            raise AssertionError("app did not become ready")
        time.sleep(0.01)


@pytest.fixture
def source(datasf_rows, classifier):
    return FakeSource(map_rows(datasf_rows, classifier))


@pytest.fixture
def client(source):
    with TestClient(create_app(SETTINGS, source=source)) as test_client:
        wait_until_ready(test_client)
        yield test_client


class TestFoodTypesNearby:
    def test_summarizes_food_types_with_vendor_and_location_counts(self, client):
        response = client.get("/api/v1/food-types/nearby", params=FIDI)

        assert response.status_code == 200
        body = response.json()
        assert body["total_vendors"] == 3
        assert body["total_locations"] == 4
        assert body["search"] == {
            "center": {"lat": 37.79, "lng": -122.401},
            "radius_m": 800,
            "include_inactive": False,
            "within_coverage": True,
            "coverage_message": None,
        }
        indian = next(t for t in body["food_types"] if t["category"] == "Indian & South Asian")
        assert indian == {
            "category": "Indian & South Asian",
            "vendor_count": 1,
            "location_count": 2,
        }

    def test_include_inactive_adds_expired_and_suspended_permits(self, client):
        params = {**FIDI, "include_inactive": "true"}

        body = client.get("/api/v1/food-types/nearby", params=params).json()

        assert body["total_locations"] == 9
        assert body["total_vendors"] == 5

    def test_outside_san_francisco_is_flagged(self, client):
        params = {"lat": 12.9716, "lng": 77.5946}

        body = client.get("/api/v1/food-types/nearby", params=params).json()

        assert body["search"]["within_coverage"] is False
        assert "outside San Francisco" in body["search"]["coverage_message"]
        assert body["food_types"] == []

    @pytest.mark.parametrize(
        ("params", "code"),
        [
            ({"lat": 91, "lng": -122.4}, "VALIDATION_ERROR"),
            ({"lat": "north", "lng": -122.4}, "VALIDATION_ERROR"),
            ({"lng": -122.4}, "VALIDATION_ERROR"),
            ({**FIDI, "radius_m": 5001}, "INVALID_RADIUS"),
            ({**FIDI, "radius_m": 0}, "INVALID_RADIUS"),
        ],
        ids=["lat-out-of-range", "lat-not-a-number", "lat-missing", "radius-too-big", "zero"],
    )
    def test_bad_parameters_are_422(self, client, params, code):
        response = client.get("/api/v1/food-types/nearby", params=params)

        assert response.status_code == 422
        assert response.json()["error"]["code"] == code


class TestFoodTrucksNearby:
    def test_returns_trucks_closest_first_with_distance(self, client):
        response = client.get("/api/v1/food-trucks/nearby", params=FIDI)

        assert response.status_code == 200
        body = response.json()
        assert body["total_matches"] == body["returned"] == 4
        distances = [truck["distance_m"] for truck in body["trucks"]]
        assert distances == sorted(distances)
        assert all(0 < d <= 800 for d in distances)
        assert {truck["status"] for truck in body["trucks"]} <= {"APPROVED", "ISSUED", "REQUESTED"}

    def test_truck_shape(self, client):
        truck = client.get("/api/v1/food-trucks/nearby", params=FIDI).json()["trucks"][0]

        assert set(truck) == {
            "id",
            "permit",
            "applicant",
            "facility_type",
            "status",
            "is_operational",
            "food_items",
            "categories",
            "address",
            "location_description",
            "location",
            "expiration_date",
            "schedule_url",
            "distance_m",
        }
        assert set(truck["location"]) == {"lat", "lng"}

    def test_category_filter(self, client):
        params = {**FIDI, "category": "indian & south asian"}

        body = client.get("/api/v1/food-trucks/nearby", params=params).json()

        assert body["total_matches"] == 2
        assert {t["permit"] for t in body["trucks"]} == {"16MFF-0126"}

    def test_limit(self, client):
        body = client.get("/api/v1/food-trucks/nearby", params={**FIDI, "limit": 1}).json()

        assert body["returned"] == 1
        assert body["total_matches"] == 4
        assert body["search"]["limit"] == 1

    def test_unknown_category_is_422_and_lists_valid_ones(self, client):
        response = client.get("/api/v1/food-trucks/nearby", params={**FIDI, "category": "Martian"})

        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "UNKNOWN_CATEGORY"
        assert "Mexican & Latin" in error["message"]

    def test_limit_over_maximum_is_422(self, client):
        response = client.get("/api/v1/food-trucks/nearby", params={**FIDI, "limit": 201})

        assert response.json()["error"]["code"] == "INVALID_LIMIT"


class TestFoodTruckById:
    def test_returns_the_truck(self, client):
        response = client.get("/api/v1/food-trucks/1022810")

        assert response.status_code == 200
        body = response.json()
        assert body["id"] == "1022810"
        assert body["permit"] == "17MFF-0181"
        assert "distance_m" not in body

    def test_unknown_id_is_404(self, client):
        response = client.get("/api/v1/food-trucks/999999999")

        assert response.status_code == 404
        assert response.json()["error"]["code"] == "TRUCK_NOT_FOUND"


class TestMeta:
    def test_reports_counts_status_and_categories(self, client):
        body = client.get("/api/v1/meta").json()

        assert body["upstream_status"] == "ok"
        assert body["counts"]["total_rows"] == 21
        assert body["counts"]["valid"] == 19
        assert body["counts"]["skipped"] == 2
        assert body["skip_reasons"] == {"missing_coordinates": 2}
        assert body["last_refreshed_at"] is not None
        assert body["last_error"] is None
        assert "Other" in body["categories"]
        assert body["query_limits"]["default_radius_m"] == SETTINGS.default_radius_m
        assert body["data_source"].endswith("/rqzj-sfat.json")

    def test_reports_a_failed_refresh(self):
        source = FakeSource(SourceUnavailable("DataSF unavailable after 4 attempts"))

        with TestClient(create_app(SETTINGS, source=source)) as client:
            deadline = time.monotonic() + 3
            while client.get("/api/v1/meta").json()["upstream_status"] == "starting":
                assert time.monotonic() < deadline
                time.sleep(0.01)
            body = client.get("/api/v1/meta").json()

        assert body["upstream_status"] == "unavailable"
        assert body["counts"] is None
        assert body["last_error"]["reason"] == "DataSF unavailable after 4 attempts"
        assert body["last_error"]["serving_stale_data"] is False


class TestBeforeFirstLoad:
    @pytest.fixture
    def cold_client(self):
        with TestClient(create_app(SETTINGS, source=HangingSource())) as test_client:
            yield test_client

    @pytest.mark.parametrize(
        "path",
        [
            "/api/v1/food-types/nearby?lat=37.79&lng=-122.401",
            "/api/v1/food-trucks/nearby?lat=37.79&lng=-122.401",
            "/api/v1/food-trucks/1022810",
        ],
    )
    def test_queries_are_503_until_the_catalog_loads(self, cold_client, path):
        response = cold_client.get(path)

        assert response.status_code == 503
        assert response.json()["error"]["code"] == "CATALOG_NOT_READY"
        assert response.headers["Retry-After"] == "5"

    def test_ready_is_503_and_health_is_200(self, cold_client):
        assert cold_client.get("/ready").status_code == 503
        assert cold_client.get("/health").status_code == 200

    def test_meta_reports_starting(self, cold_client):
        body = cold_client.get("/api/v1/meta").json()

        assert body["upstream_status"] == "starting"
        assert body["counts"] is None


def test_ready_is_200_after_the_first_load(client):
    assert client.get("/ready").json() == {"status": "ready"}


def test_docs_list_every_endpoint(client):
    paths = client.get("/openapi.json").json()["paths"]

    assert {
        "/api/v1/food-types/nearby",
        "/api/v1/food-trucks/nearby",
        "/api/v1/food-trucks/{objectid}",
        "/api/v1/meta",
    } <= set(paths)
