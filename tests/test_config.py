import pytest
from pydantic import ValidationError

from app.config import Settings


def make_settings(**overrides) -> Settings:
    # _env_file=None keeps a developer's local .env from leaking into tests.
    return Settings(_env_file=None, **overrides)


def test_defaults_are_sensible():
    settings = make_settings()

    assert settings.app_env == "development"
    assert settings.default_radius_m == 800
    assert settings.max_radius_m == 5000
    assert settings.datasf_app_token is None
    assert settings.datasf_dataset_url == "https://data.sfgov.org/resource/rqzj-sfat.json"


def test_environment_variables_override_defaults(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("HTTP_MAX_RETRIES", "5")
    monkeypatch.setenv("LOG_LEVEL", "debug")

    settings = make_settings()

    assert settings.app_env == "production"
    assert settings.http_max_retries == 5
    assert settings.log_level == "DEBUG"


def test_cors_origins_are_split_and_trimmed():
    settings = make_settings(cors_origins=" http://a.test , http://b.test,, ")

    assert settings.cors_origins_list == ["http://a.test", "http://b.test"]


def test_blank_app_token_is_treated_as_missing(monkeypatch):
    monkeypatch.setenv("DATASF_APP_TOKEN", "  ")

    assert make_settings().datasf_app_token is None


def test_app_token_is_hidden_in_repr(monkeypatch):
    monkeypatch.setenv("DATASF_APP_TOKEN", "super-secret")

    settings = make_settings()

    assert settings.datasf_app_token.get_secret_value() == "super-secret"
    assert "super-secret" not in repr(settings)


def test_invalid_number_is_rejected(monkeypatch):
    monkeypatch.setenv("HTTP_TIMEOUT_S", "not-a-number")

    with pytest.raises(ValidationError):
        make_settings()


def test_inconsistent_radius_limits_are_rejected():
    with pytest.raises(ValidationError):
        make_settings(default_radius_m=6000, max_radius_m=5000)


def test_base_url_must_be_http():
    with pytest.raises(ValidationError):
        make_settings(datasf_base_url="ftp://example.com")
