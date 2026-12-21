"""HTTP client for the DataSF (Socrata) Mobile Food Facility Permit dataset.

Every outgoing call goes through here, so the policies for talking to an unreliable
third party live in one place:

- a timeout on every request,
- retries with exponential backoff and jitter for transient failures (timeouts,
  connection errors, 429 and 5xx), honouring `Retry-After`; other 4xx are not retried,
- pagination that is safe however large the dataset grows,
- validation of the response shape before anything downstream sees it,
- one structured log line per attempt, never including the app token.
"""

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from app.application.ports import SourceUnavailable
from app.config import Settings

logger = logging.getLogger(__name__)

PAGE_SIZE = 1000
MAX_PAGES = 50
MAX_RETRY_AFTER_S = 30.0

Sleep = Callable[[float], Awaitable[None]]


class UpstreamError(SourceUnavailable):
    """DataSF answered, but with something we cannot use (bad status or payload)."""


class UpstreamUnavailable(UpstreamError):
    """DataSF could not be reached successfully within the retry budget."""


class DataSFClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        settings: Settings,
        *,
        sleep: Sleep = asyncio.sleep,
        page_size: int = PAGE_SIZE,
    ) -> None:
        self._http = http
        self._url = settings.datasf_dataset_url
        self._timeout = httpx.Timeout(settings.http_timeout_s)
        self._max_attempts = settings.http_max_retries + 1
        self._backoff_base_s = settings.http_backoff_base_s
        self._sleep = sleep
        self._page_size = page_size
        token = settings.datasf_app_token
        self._headers = {"X-App-Token": token.get_secret_value()} if token else {}

    async def fetch_all_rows(self) -> list[dict[str, Any]]:
        """Fetch the whole dataset, one page at a time, in a stable order."""
        rows: list[dict[str, Any]] = []
        for page in range(MAX_PAGES):
            params = {
                "$limit": self._page_size,
                "$offset": page * self._page_size,
                "$order": "objectid",
            }
            batch = await self._get_page(params)
            rows.extend(batch)
            if len(batch) < self._page_size:
                return rows
        raise UpstreamError(f"dataset exceeded {MAX_PAGES} pages of {self._page_size} rows")

    async def _get_page(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        url = str(httpx.URL(self._url, params=params))
        last_failure = "no attempt made"

        for attempt in range(1, self._max_attempts + 1):
            started = time.perf_counter()
            retry_after: float | None = None
            try:
                response = await self._http.get(
                    self._url, params=params, headers=self._headers, timeout=self._timeout
                )
            except httpx.TransportError as exc:
                last_failure = type(exc).__name__
                self._log_attempt(logging.WARNING, url, attempt, started, error=last_failure)
            else:
                status = response.status_code
                if response.is_success:
                    self._log_attempt(logging.INFO, url, attempt, started, status=status)
                    return self._parse(response)
                if status == 429 or status >= 500:
                    last_failure = f"HTTP {status}"
                    retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                    self._log_attempt(logging.WARNING, url, attempt, started, status=status)
                else:
                    self._log_attempt(logging.ERROR, url, attempt, started, status=status)
                    raise UpstreamError(_describe_client_error(response))

            if attempt < self._max_attempts:
                await self._sleep(self._backoff_delay(attempt, retry_after))

        raise UpstreamUnavailable(
            f"DataSF unavailable after {self._max_attempts} attempts: {last_failure}"
        )

    def _backoff_delay(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(retry_after, MAX_RETRY_AFTER_S)
        base = self._backoff_base_s
        return base * 2 ** (attempt - 1) + random.uniform(0, base)

    @staticmethod
    def _parse(response: httpx.Response) -> list[dict[str, Any]]:
        try:
            payload = response.json()
        except ValueError as exc:
            raise UpstreamError("DataSF response is not valid JSON") from exc
        if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
            raise UpstreamError("DataSF response is not a JSON list of objects")
        return payload

    def _log_attempt(
        self,
        level: int,
        url: str,
        attempt: int,
        started: float,
        *,
        status: int | None = None,
        error: str | None = None,
    ) -> None:
        logger.log(
            level,
            "DataSF request",
            extra={
                "url": url,
                "attempt": attempt,
                "max_attempts": self._max_attempts,
                "status": status,
                "error": error,
                "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            },
        )


def _parse_retry_after(value: str | None) -> float | None:
    """`Retry-After` is either a number of seconds or an HTTP date."""
    if not value:
        return None
    try:
        return max(float(value), 0.0)
    except ValueError:
        pass
    try:
        retry_at = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max((retry_at - datetime.now(UTC)).total_seconds(), 0.0)


def _describe_client_error(response: httpx.Response) -> str:
    message = f"DataSF returned HTTP {response.status_code}"
    if response.is_redirect:
        message += f" redirecting to {response.headers.get('Location')}; check DATASF_BASE_URL"
    return message
