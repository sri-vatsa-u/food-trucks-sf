import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from fakes import HangingSource


@pytest.fixture
def app():
    return create_app(Settings(_env_file=None, app_env="test"), source=HangingSource())


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def test_health_is_always_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_is_503_before_catalog_is_loaded(client):
    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "CATALOG_NOT_READY"


def test_ready_is_200_once_catalog_is_loaded(app, client):
    app.state.readiness.mark_ready()

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_openapi_docs_are_served(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").json()["info"]["title"] == "Food Trucks SF"
