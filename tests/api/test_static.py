import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from fakes import HangingSource

INDEX_HTML = "<!doctype html><title>Food Trucks SF</title>"


@pytest.fixture
def dist_dir(tmp_path):
    (tmp_path / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('hi')", encoding="utf-8")
    return tmp_path


def client_for(web_dist_dir) -> TestClient:
    settings = Settings(_env_file=None, app_env="test", web_dist_dir=web_dist_dir)
    return TestClient(create_app(settings, source=HangingSource()))


def test_root_serves_the_front_end(dist_dir):
    with client_for(dist_dir) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.text == INDEX_HTML


def test_static_assets_are_served(dist_dir):
    with client_for(dist_dir) as client:
        response = client.get("/assets/app.js")

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


def test_api_routes_take_precedence_over_static_files(dist_dir):
    with client_for(dist_dir) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/api/v1/meta").json()["upstream_status"] == "starting"
        assert client.get("/docs").status_code == 200


def test_unknown_paths_still_get_the_json_error_format(dist_dir):
    with client_for(dist_dir) as client:
        response = client.get("/api/v1/nope")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert "X-Request-ID" in response.headers


def test_without_a_build_the_root_is_a_json_404(tmp_path):
    with client_for(tmp_path / "missing") as client:
        response = client.get("/")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
