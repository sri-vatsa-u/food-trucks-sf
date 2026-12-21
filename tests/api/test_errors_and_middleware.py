import logging
import uuid

import pytest
from fastapi import Query
from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.errors import (
    CatalogNotReady,
    InvalidCoordinates,
    InvalidLimit,
    InvalidRadius,
    TruckNotFound,
    UnknownCategory,
)
from app.main import create_app
from fakes import HangingSource

DOMAIN_ERROR_CASES = [
    (
        "coords",
        InvalidCoordinates("latitude must be between -90 and 90"),
        422,
        "INVALID_COORDINATES",
    ),
    ("radius", InvalidRadius("radius_m must be between 50 and 5000"), 422, "INVALID_RADIUS"),
    ("limit", InvalidLimit("limit must be between 1 and 200"), 422, "INVALID_LIMIT"),
    ("category", UnknownCategory("Martian", ["Asian"]), 422, "UNKNOWN_CATEGORY"),
    ("truck", TruckNotFound("999"), 404, "TRUCK_NOT_FOUND"),
    ("not-ready", CatalogNotReady(), 503, "CATALOG_NOT_READY"),
]


def raiser(error: Exception):
    def raise_error() -> None:
        raise error

    return raise_error


@pytest.fixture
def app(tmp_path):
    # No front-end build: a static mount at "/" would shadow the test routes added below.
    settings = Settings(_env_file=None, app_env="test", web_dist_dir=tmp_path / "no-build")
    app = create_app(settings, source=HangingSource())

    for name, error, _, _ in DOMAIN_ERROR_CASES:
        app.add_api_route(f"/test/raise/{name}", raiser(error))

    def crash() -> None:
        raise RuntimeError("secret internal detail")

    def needs_number(n: int = Query(ge=1)) -> dict[str, int]:
        return {"n": n}

    app.add_api_route("/test/crash", crash)
    app.add_api_route("/test/number", needs_number)
    return app


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def assert_error_shape(response, status_code: int, code: str) -> dict:
    assert response.status_code == status_code
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "request_id"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]
    return body["error"]


class TestRequestId:
    def test_supplied_request_id_is_echoed(self, client):
        response = client.get("/health", headers={"X-Request-ID": "abc-123_XYZ"})

        assert response.headers["X-Request-ID"] == "abc-123_XYZ"

    def test_request_id_is_generated_when_absent(self, client):
        response = client.get("/health")

        assert uuid.UUID(response.headers["X-Request-ID"])

    @pytest.mark.parametrize("bad_id", ["has spaces", "x" * 65, "semi;colon", "new\tline"])
    def test_invalid_request_id_is_replaced(self, client, bad_id):
        response = client.get("/health", headers={"X-Request-ID": bad_id})

        assert response.headers["X-Request-ID"] != bad_id
        assert uuid.UUID(response.headers["X-Request-ID"])

    def test_each_request_gets_its_own_id(self, client):
        first = client.get("/health").headers["X-Request-ID"]
        second = client.get("/health").headers["X-Request-ID"]

        assert first != second

    def test_error_body_carries_the_supplied_request_id(self, client):
        response = client.get("/no-such-route", headers={"X-Request-ID": "trace-me"})

        assert response.json()["error"]["request_id"] == "trace-me"


class TestAccessLog:
    def test_one_access_line_per_request(self, client, caplog):
        caplog.set_level(logging.INFO, logger="app.api.middleware")

        client.get("/health", headers={"X-Request-ID": "log-me"})

        lines = [r for r in caplog.records if r.getMessage() == "request completed"]
        assert len(lines) == 1
        assert lines[0].method == "GET"
        assert lines[0].path == "/health"
        assert lines[0].status == 200
        assert lines[0].duration_ms >= 0


class TestErrorFormat:
    @pytest.mark.parametrize(
        ("name", "error", "status_code", "code"),
        DOMAIN_ERROR_CASES,
        ids=[case[0] for case in DOMAIN_ERROR_CASES],
    )
    def test_domain_errors_map_to_status_and_code(self, client, name, error, status_code, code):
        body = assert_error_shape(client.get(f"/test/raise/{name}"), status_code, code)

        assert body["message"] == str(error)

    def test_catalog_not_ready_suggests_when_to_retry(self, client):
        response = client.get("/test/raise/not-ready")

        assert response.headers["Retry-After"] == "5"

    def test_request_validation_error_names_the_parameter(self, client):
        body = assert_error_shape(client.get("/test/number?n=0"), 422, "VALIDATION_ERROR")

        assert body["message"].startswith("n: ")

    def test_missing_parameter_is_a_validation_error(self, client):
        assert_error_shape(client.get("/test/number"), 422, "VALIDATION_ERROR")

    def test_unknown_route_is_not_found(self, client):
        assert_error_shape(client.get("/no-such-route"), 404, "NOT_FOUND")

    def test_wrong_method_is_method_not_allowed(self, client):
        response = client.post("/health")

        assert_error_shape(response, 405, "METHOD_NOT_ALLOWED")
        assert "GET" in response.headers["Allow"]

    def test_ready_uses_the_shared_error_format(self, client):
        assert_error_shape(client.get("/ready"), 503, "CATALOG_NOT_READY")


class TestErrorBoundary:
    def test_unhandled_error_returns_500_without_leaking_details(self, client, caplog):
        response = client.get("/test/crash", headers={"X-Request-ID": "crash-1"})

        body = assert_error_shape(response, 500, "INTERNAL_ERROR")
        assert "secret internal detail" not in response.text
        assert "Traceback" not in response.text
        assert body["request_id"] == "crash-1"

        logged = [r for r in caplog.records if r.getMessage() == "unhandled error"]
        assert len(logged) == 1
        assert logged[0].exc_info is not None

    def test_unhandled_error_is_access_logged_as_500(self, client, caplog):
        caplog.set_level(logging.INFO, logger="app.api.middleware")

        client.get("/test/crash")

        lines = [r for r in caplog.records if r.getMessage() == "request completed"]
        assert lines[-1].status == 500
