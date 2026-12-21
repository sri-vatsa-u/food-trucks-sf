import httpx
import pytest
import respx

from app.config import Settings
from app.infrastructure.datasf_client import DataSFClient, UpstreamError, UpstreamUnavailable

URL = "https://data.sf.gov/resource/rqzj-sfat.json"
TOKEN = "secret-app-token"


@pytest.fixture
def delays() -> list[float]:
    return []


@pytest.fixture
async def make_client(delays):
    clients: list[httpx.AsyncClient] = []

    def factory(page_size: int = 1000, **overrides) -> DataSFClient:
        async def fake_sleep(seconds: float) -> None:
            delays.append(seconds)

        settings = Settings(
            _env_file=None, http_max_retries=2, http_backoff_base_s=0.5, **overrides
        )
        http = httpx.AsyncClient()
        clients.append(http)
        return DataSFClient(http, settings, sleep=fake_sleep, page_size=page_size)

    yield factory
    for http in clients:
        await http.aclose()


def rows(*ids: int) -> list[dict]:
    return [{"objectid": str(i)} for i in ids]


@respx.mock
async def test_fetches_every_page_in_a_stable_order(make_client):
    def by_offset(request: httpx.Request) -> httpx.Response:
        pages = {"0": rows(1, 2), "2": rows(3, 4), "4": rows(5)}
        return httpx.Response(200, json=pages[request.url.params["$offset"]])

    route = respx.get(URL).mock(side_effect=by_offset)

    result = await make_client(page_size=2).fetch_all_rows()

    assert [row["objectid"] for row in result] == ["1", "2", "3", "4", "5"]
    assert route.call_count == 3
    params = route.calls.last.request.url.params
    assert params["$limit"] == "2"
    assert params["$order"] == "objectid"


@respx.mock
async def test_stops_when_a_page_is_exactly_empty(make_client):
    pages = iter([rows(1, 2), []])
    route = respx.get(URL).mock(side_effect=lambda _: httpx.Response(200, json=next(pages)))

    assert len(await make_client(page_size=2).fetch_all_rows()) == 2
    assert route.call_count == 2


@respx.mock
async def test_retries_server_errors_with_backoff(make_client, delays):
    route = respx.get(URL).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=rows(1))]
    )

    result = await make_client().fetch_all_rows()

    assert result == rows(1)
    assert route.call_count == 2
    assert len(delays) == 1
    assert 0.5 <= delays[0] <= 1.0


@respx.mock
async def test_backoff_grows_exponentially(make_client, delays):
    respx.get(URL).mock(
        side_effect=[httpx.Response(500), httpx.Response(502), httpx.Response(200, json=[])]
    )

    await make_client().fetch_all_rows()

    assert 0.5 <= delays[0] <= 1.0
    assert 1.0 <= delays[1] <= 1.5


@respx.mock
async def test_rate_limit_honours_retry_after(make_client, delays):
    respx.get(URL).mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(200, json=rows(1)),
        ]
    )

    await make_client().fetch_all_rows()

    assert delays == [7.0]


@respx.mock
async def test_retry_after_is_capped(make_client, delays):
    respx.get(URL).mock(
        side_effect=[
            httpx.Response(503, headers={"Retry-After": "3600"}),
            httpx.Response(200, json=[]),
        ]
    )

    await make_client().fetch_all_rows()

    assert delays == [30.0]


@pytest.mark.parametrize("status", [400, 403, 404])
@respx.mock
async def test_client_errors_are_not_retried(make_client, delays, status):
    route = respx.get(URL).mock(return_value=httpx.Response(status))

    with pytest.raises(UpstreamError) as exc_info:
        await make_client().fetch_all_rows()

    assert not isinstance(exc_info.value, UpstreamUnavailable)
    assert route.call_count == 1
    assert delays == []


@respx.mock
async def test_redirects_are_reported_not_followed(make_client):
    respx.get(URL).mock(
        return_value=httpx.Response(301, headers={"Location": "https://elsewhere.example/"})
    )

    with pytest.raises(UpstreamError, match="DATASF_BASE_URL"):
        await make_client().fetch_all_rows()


@respx.mock
async def test_repeated_timeouts_raise_upstream_unavailable(make_client, delays):
    route = respx.get(URL).mock(side_effect=httpx.ConnectTimeout("timed out"))

    with pytest.raises(UpstreamUnavailable, match="3 attempts: ConnectTimeout"):
        await make_client().fetch_all_rows()

    assert route.call_count == 3
    assert len(delays) == 2


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<html>maintenance</html>"),
        httpx.Response(200, json={"error": "not a list"}),
        httpx.Response(200, json=[{"objectid": "1"}, "not-an-object"]),
    ],
)
@respx.mock
async def test_malformed_payloads_are_rejected(make_client, response):
    respx.get(URL).mock(return_value=response)

    with pytest.raises(UpstreamError):
        await make_client().fetch_all_rows()


@respx.mock
async def test_app_token_is_sent_but_never_logged(make_client, caplog):
    route = respx.get(URL).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=rows(1))]
    )
    caplog.set_level("DEBUG")

    await make_client(datasf_app_token=TOKEN).fetch_all_rows()

    assert route.calls.last.request.headers["X-App-Token"] == TOKEN
    assert TOKEN not in caplog.text
    assert all(TOKEN not in str(vars(record)) for record in caplog.records)


@respx.mock
async def test_no_token_header_without_a_token(make_client):
    route = respx.get(URL).mock(return_value=httpx.Response(200, json=[]))

    await make_client().fetch_all_rows()

    assert "X-App-Token" not in route.calls.last.request.headers


@respx.mock
async def test_each_attempt_is_logged_with_status_and_latency(make_client, caplog):
    respx.get(URL).mock(side_effect=[httpx.Response(503), httpx.Response(200, json=[])])
    caplog.set_level("INFO", logger="app.infrastructure.datasf_client")

    await make_client().fetch_all_rows()

    attempts = [r for r in caplog.records if r.getMessage() == "DataSF request"]
    assert [(r.attempt, r.status) for r in attempts] == [(1, 503), (2, 200)]
    assert all(r.latency_ms >= 0 and "offset=0" in r.url for r in attempts)
