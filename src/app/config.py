"""Application settings, read from environment variables (and an optional `.env` file).

This module is the only place that reads the environment. Everything else receives a
`Settings` instance, which keeps configuration explicit and easy to override in tests.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Runtime
    app_env: Literal["development", "test", "production"] = "development"
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: LogLevel = "INFO"
    cors_origins: str = "http://localhost:5173,http://localhost:8000"

    # Upstream data source (DataSF Socrata API)
    # data.sfgov.org now 301-redirects here; calling the canonical host avoids the extra hop.
    datasf_base_url: str = "https://data.sf.gov/resource"
    datasf_dataset_id: str = "rqzj-sfat"
    datasf_app_token: SecretStr | None = None
    # A cold DataSF query was measured at 8-12 s before its first byte; warm ones take ~3 s.
    http_timeout_s: float = Field(default=30.0, gt=0)
    http_max_retries: int = Field(default=3, ge=0, le=10)
    http_backoff_base_s: float = Field(default=0.5, ge=0)

    # Catalog refresh and classification
    refresh_interval_s: int = Field(default=3600, ge=60)
    category_config_path: Path = Path("config/food_categories.json")

    # Built front-end (`npm run build` in web/). Served at `/` when present.
    web_dist_dir: Path = Path("web/dist")

    # Query limits
    default_radius_m: int = Field(default=800, gt=0)
    min_radius_m: int = Field(default=50, gt=0)
    max_radius_m: int = Field(default=5000, gt=0)
    default_limit: int = Field(default=50, gt=0)
    max_limit: int = Field(default=200, gt=0)

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("datasf_app_token", mode="before")
    @classmethod
    def _blank_token_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("datasf_base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("DATASF_BASE_URL must start with http:// or https://")
        return value.rstrip("/")

    @model_validator(mode="after")
    def _check_limits(self) -> "Settings":
        if not self.min_radius_m <= self.default_radius_m <= self.max_radius_m:
            raise ValueError("Expected MIN_RADIUS_M <= DEFAULT_RADIUS_M <= MAX_RADIUS_M")
        if self.default_limit > self.max_limit:
            raise ValueError("Expected DEFAULT_LIMIT <= MAX_LIMIT")
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def datasf_dataset_url(self) -> str:
        return f"{self.datasf_base_url}/{self.datasf_dataset_id}.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
