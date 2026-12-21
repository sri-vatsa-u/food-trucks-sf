# Food Trucks SF

[![CI](https://github.com/sri-vatsa-u/food-trucks-sf/actions/workflows/ci.yml/badge.svg)](https://github.com/sri-vatsa-u/food-trucks-sf/actions/workflows/ci.yml)

A JSON REST API, with a small map front-end, that answers one question: **what types of food trucks might be found near a given location in San Francisco?**

- **Live app:** https://food-trucks-sf-w2ff.onrender.com
- **API docs (Swagger):** https://food-trucks-sf-w2ff.onrender.com/docs
- **Demo video:** [Google Drive](https://drive.google.com/drive/folders/1tFAh90aWlrW15M2XPRtFWhFq-jnJ00HM?usp=sharing)
- **Data:** DataSF [Mobile Food Facility Permit](https://data.sf.gov/Economy-and-Community/Mobile-Food-Facility-Permit/rqzj-sfat) dataset, refreshed hourly

> Hosted on Render's free tier, which sleeps when idle. The first request after a quiet period can take up to a minute while the service wakes up and loads the data.

Built as a **back-end track** solution to the Food Trucks coding challenge.

## Contents

- [The question this answers](#the-question-this-answers)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [Architecture](#architecture)
- [Design decisions and trade-offs](#design-decisions-and-trade-offs)
- [Outgoing calls to DataSF](#outgoing-calls-to-datasf)
- [Logging and error handling](#logging-and-error-handling)
- [Testing](#testing)
- [Deployment](#deployment)
- [Code provenance](#code-provenance)
- [My experience with this stack](#my-experience-with-this-stack)
- [Known limitations and future work](#known-limitations-and-future-work)
- [Developer](#developer)

## The question this answers

Given a point on the map and a radius, the service tells you **which kinds of food** are on offer nearby, and how many vendors and vending spots offer each one. That summary is the primary answer, served by `GET /api/v1/food-types/nearby`. The list of individual trucks (`GET /api/v1/food-trucks/nearby`) is secondary: it lets you drill into one food type and see the trucks on the map.

In the UI, the food-type list in the sidebar is the answer. Picking a type filters the markers on the map.

![Map UI: food types near the Ferry Building with vendor and spot counts, and a truck popup](docs/screenshot.png)

## Quick start

Prerequisites: **Python 3.12** and, for the front-end, **Node.js 22 LTS** (20.19+ also works). Docker is optional.

### Back-end

```bash
git clone https://github.com/sri-vatsa-u/food-trucks-sf.git
cd food-trucks-sf
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env               # optional: every setting has a default

uvicorn app.main:app --reload --port 8000
```

Then open http://localhost:8000/docs. `/ready` returns 200 a few seconds after start-up, once the first DataSF load has finished.

### Front-end

```bash
cd web
npm ci
npm run dev        # http://localhost:5173, proxies /api to the back-end on :8000
npm run build      # type-checks and writes web/dist, which the back-end serves at /
```

After `npm run build`, restarting the back-end serves the whole app from http://localhost:8000.

### Tests and lint

```bash
pytest -q                  # 229 tests, all offline, a few seconds
ruff check .
ruff format --check .
```

### Docker

```bash
docker build -t food-trucks-sf .
docker run --rm -p 8000:8000 food-trucks-sf
```

The image is built in two stages: Node builds the front-end, then a slim Python image runs the API and serves the built files. It runs as a non-root user.

## Configuration

All settings come from environment variables (or a `.env` file), read in one place, [`src/app/config.py`](src/app/config.py), with pydantic-settings. Invalid values stop the app at start-up with a clear message. [`.env.example`](.env.example) lists them all.

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | `development`, `test` or `production`. Logged at start-up. |
| `PORT` | `8000` | Port for uvicorn (Render sets this). |
| `LOG_LEVEL` | `INFO` | Root log level. |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:8000` | Comma-separated origins allowed to call the API from a browser (GET only). |
| `DATASF_BASE_URL` | `https://data.sf.gov/resource` | Socrata API base. The old `data.sfgov.org` host now answers with a 301. |
| `DATASF_DATASET_ID` | `rqzj-sfat` | Mobile Food Facility Permit dataset. |
| `DATASF_APP_TOKEN` | _(empty)_ | Optional Socrata app token for a higher rate limit. Sent as `X-App-Token`, never logged. |
| `HTTP_TIMEOUT_S` | `30` | Timeout per DataSF request. Cold queries were measured at 8 to 12 s. |
| `HTTP_MAX_RETRIES` | `3` | Retries after the first attempt, for timeouts, connection errors, 429 and 5xx. |
| `HTTP_BACKOFF_BASE_S` | `0.5` | Base delay for exponential backoff with jitter. |
| `REFRESH_INTERVAL_S` | `3600` | How often the catalog is reloaded (minimum 60). |
| `CATEGORY_CONFIG_PATH` | `config/food_categories.json` | Keyword map used to classify food. |
| `WEB_DIST_DIR` | `web/dist` | Built front-end, served at `/` if it exists. |
| `DEFAULT_RADIUS_M` | `800` | Radius used when a request doesn't give one. |
| `MIN_RADIUS_M` / `MAX_RADIUS_M` | `50` / `5000` | Allowed radius range. |
| `DEFAULT_LIMIT` / `MAX_LIMIT` | `50` / `200` | Default and maximum number of trucks returned. |

## API reference

Everything is JSON, under `/api/v1`, and read-only (GET). Interactive docs with examples are at [`/docs`](https://food-trucks-sf-w2ff.onrender.com/docs).

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/food-types/nearby` | **The core answer.** Food types near a point, with vendor and location counts. |
| GET | `/api/v1/food-trucks/nearby` | Trucks near a point, closest first, optionally filtered by food type. |
| GET | `/api/v1/food-trucks/{objectid}` | One truck location by its DataSF `objectid`. |
| GET | `/api/v1/meta` | Data freshness, row counts, upstream status, valid categories and limits. |
| GET | `/health` | Liveness: 200 whenever the process is up. |
| GET | `/ready` | Readiness: 200 once the catalog has loaded, 503 before that. |
| GET | `/docs` | Swagger UI. |

Shared query parameters for the two `nearby` endpoints:

| Parameter | Required | Notes |
|---|---|---|
| `lat`, `lng` | yes | Search center. `lat` in [-90, 90], `lng` in [-180, 180]. |
| `radius_m` | no | Defaults to `DEFAULT_RADIUS_M`; must be within the configured range. |
| `include_inactive` | no | `false` by default. `true` also includes EXPIRED and SUSPEND permits. |

### Food types near a point

```bash
curl "https://food-trucks-sf-w2ff.onrender.com/api/v1/food-types/nearby?lat=37.7955&lng=-122.3937&radius_m=800"
```

```json
{
  "search": {
    "center": { "lat": 37.7955, "lng": -122.3937 },
    "radius_m": 800.0,
    "include_inactive": false,
    "within_coverage": true,
    "coverage_message": null
  },
  "total_vendors": 14,
  "total_locations": 17,
  "food_types": [
    { "category": "Sandwiches & Deli", "vendor_count": 4, "location_count": 4 },
    { "category": "Asian", "vendor_count": 3, "location_count": 5 },
    { "category": "Other", "vendor_count": 3, "location_count": 4 }
  ]
}
```

(Trimmed: the real response lists all 14 food types found near the Ferry Building.)

- `vendor_count` is the number of **distinct permits** offering that food type in the area. `location_count` is the number of vending spots. One vendor can hold a permit for many spots, so the two differ.
- Results are sorted by `vendor_count`, then `location_count`, then name.
- A truck can belong to several food types, so the per-type counts can add up to more than the totals.
- For a point outside San Francisco the response is still 200, with `within_coverage: false`, a `coverage_message`, and an empty list.

### Trucks near a point

Extra parameters: `category` (case-insensitive; see `/meta` for valid names) and `limit` (1 to `MAX_LIMIT`).

```bash
curl "https://food-trucks-sf-w2ff.onrender.com/api/v1/food-trucks/nearby?lat=37.7955&lng=-122.3937&category=asian&limit=1"
```

```json
{
  "search": { "center": { "lat": 37.7955, "lng": -122.3937 }, "radius_m": 800.0, "include_inactive": false,
              "within_coverage": true, "coverage_message": null, "category": "asian", "limit": 1 },
  "total_matches": 5,
  "returned": 1,
  "trucks": [
    {
      "id": "1163791",
      "permit": "18MFF-0028",
      "applicant": "SOHOMEI, LLC",
      "facility_type": "Truck",
      "status": "REQUESTED",
      "is_operational": true,
      "food_items": "COLD TRUCK. Deli: bbq chicken skewer: Chinese spring roll: Chinese fried rice/noodle: ...",
      "categories": ["American Comfort Food", "Asian", "BBQ & Grill", "Snacks & Cold Truck", "..."],
      "address": "432 CLAY ST",
      "location_description": "CLAY ST: BATTERY ST to SANSOME ST (400 - 499)",
      "location": { "lat": 37.795105560981405, "lng": -122.40087663372626 },
      "expiration_date": "2019-07-15",
      "schedule_url": "http://bsm.sfdpw.org/PermitsTracker/reports/report.aspx?...",
      "distance_m": 632.1
    }
  ]
}
```

`total_matches` counts every match before `limit` is applied.

### One truck

```bash
curl "https://food-trucks-sf-w2ff.onrender.com/api/v1/food-trucks/1163791"
```

Returns the same truck object as above, without `distance_m`. An unknown id returns 404 `TRUCK_NOT_FOUND`.

### Meta

```bash
curl "https://food-trucks-sf-w2ff.onrender.com/api/v1/meta"
```

```json
{
  "data_source": "https://data.sf.gov/resource/rqzj-sfat.json",
  "upstream_status": "ok",
  "last_refreshed_at": "2026-12-21T07:57:09.836363Z",
  "last_refresh_duration_ms": 813.1,
  "refresh_interval_s": 3600,
  "counts": { "total_rows": 502, "valid": 465, "skipped": 37, "operational": 131 },
  "skip_reasons": { "missing_coordinates": 37 },
  "consecutive_failures": 0,
  "last_error": null,
  "categories": ["Mexican & Latin", "Asian", "Indian & South Asian", "..."],
  "query_limits": { "default_radius_m": 800, "min_radius_m": 50, "max_radius_m": 5000,
                    "default_limit": 50, "max_limit": 200 }
}
```

`upstream_status` is `starting` before the first load, `ok` after a successful refresh, `degraded` when the latest refresh failed but older data is still being served, and `unavailable` if no load has ever succeeded.

### Errors

Every error, whatever its cause, has the same shape:

```json
{ "error": { "code": "INVALID_RADIUS", "message": "radius_m must be between 50 and 5000, got 9000", "request_id": "791af60e-9423-442c-9176-926a97378fc8" } }
```

| HTTP | `code` | When |
|---|---|---|
| 422 | `VALIDATION_ERROR` | A parameter is missing, the wrong type, or out of range (for example `lat=999`). The message names the parameter. |
| 422 | `INVALID_COORDINATES` | Coordinates rejected by the domain model. |
| 422 | `INVALID_RADIUS` | `radius_m` outside the configured range. |
| 422 | `INVALID_LIMIT` | `limit` outside 1 to `MAX_LIMIT`. |
| 422 | `UNKNOWN_CATEGORY` | `category` doesn't match a known food type. The message lists the valid ones. |
| 404 | `TRUCK_NOT_FOUND` | No truck with that `objectid`. |
| 404 | `NOT_FOUND` | Unknown path. |
| 405 | `METHOD_NOT_ALLOWED` | Anything other than GET. |
| 503 | `CATALOG_NOT_READY` | The data hasn't loaded yet (just after start-up). Includes `Retry-After: 5`. |
| 500 | `INTERNAL_ERROR` | An unexpected bug. The client gets no stack trace; the full trace is logged against the same `request_id`. |

Every response carries an `X-Request-ID` header. Clients can send their own (letters, digits, `-` and `_`, up to 64 characters); otherwise one is generated.

## Architecture

The code follows **Clean Architecture**: four layers, with dependencies pointing inward only.

```mermaid
flowchart TB
  subgraph apiLayer ["api (FastAPI)"]
    Routers["routers, schemas, deps"]
    Middleware["request id, access log, error boundary"]
    Errors["error handlers"]
  end
  subgraph appLayer ["application (use cases and ports)"]
    UseCases["RefreshCatalog, SummarizeNearbyFoodTypes, FindNearbyTrucks, GetTruckById"]
    Ports["ports: FoodTruckSource, FoodTruckRepository, EventPublisher"]
    Handlers["event handlers: ReadinessTracker, DataQualityLogger, MetaRecorder"]
  end
  subgraph domainLayer ["domain (pure Python)"]
    Model["GeoPoint, SearchArea, BoundingBox, PermitStatus, FoodTruck"]
    Services["FoodCategoryClassifier"]
    Events["domain events and errors"]
  end
  subgraph infraLayer ["infrastructure (adapters)"]
    Client["DataSFClient (httpx)"]
    ACL["acl_mapper (anti-corruption layer)"]
    Repo["InMemoryFoodTruckRepository"]
    Bus["InMemoryEventBus"]
    Refresher["CatalogRefresher"]
  end
  Main["main.py (composition root)"]

  apiLayer --> appLayer
  appLayer --> domainLayer
  infraLayer --> appLayer
  infraLayer --> domainLayer
  Main --> apiLayer
  Main --> infraLayer
```

| Layer | Folder | Knows about |
|---|---|---|
| Domain | [`src/app/domain`](src/app/domain) | Nothing else in the app. No FastAPI, pydantic or httpx. |
| Application | [`src/app/application`](src/app/application) | The domain. Talks to the outside world only through ports (Python `Protocol`s). |
| Infrastructure | [`src/app/infrastructure`](src/app/infrastructure) | Implements the ports: the DataSF client, the anti-corruption mapper, the in-memory repository, the event bus and the background refresher. |
| API | [`src/app/api`](src/app/api) | HTTP only: routing, response models, error mapping, middleware. |
| Composition root | [`src/app/main.py`](src/app/main.py) | The only module that knows every concrete class and wires them together. |

The dependency rule is enforced by a test: [`tests/domain/test_domain_purity.py`](tests/domain/test_domain_purity.py) parses every domain module and fails if it imports a framework or an outer layer.

### Domain-driven design

- **Ubiquitous language:** a `FoodTruck` is one permitted vending location; a `GeoPoint` is a coordinate; a `SearchArea` is a point plus a radius; `PermitStatus` is the permit's state; a food category is a type of food such as "Mexican & Latin".
- **Value objects** are immutable and validate themselves: `GeoPoint` rejects out-of-range coordinates; `SearchArea` rejects a radius that isn't a positive finite number. Distance uses the haversine formula.
- **Entity:** `FoodTruck`, whose identity is the DataSF `objectid` (see the decisions below for why not `permit`).
- **Domain rule:** `PermitStatus.is_operational` defines which permits count as active.
- **Domain service:** `FoodCategoryClassifier` turns free-text food descriptions into a set of categories, using a keyword map loaded from config.
- **Anti-corruption layer:** [`acl_mapper.py`](src/app/infrastructure/acl_mapper.py) is the only code that knows DataSF's raw row format: every value is a string, `0` coordinates mean "unknown", optional fields go missing, and dates and statuses use DataSF's own formats. Everything past it works with clean domain objects. Unusable rows are skipped and counted by reason, never silently dropped.

### Event-driven refresh

```mermaid
sequenceDiagram
  participant R as CatalogRefresher
  participant U as RefreshCatalog
  participant S as DataSFFoodTruckSource
  participant Repo as Repository
  participant B as InMemoryEventBus
  participant H as Handlers

  R->>U: execute() on start-up, then hourly
  U->>S: fetch_snapshot()
  S-->>U: trucks and skip counts
  alt upstream OK
    U->>Repo: replace_all(trucks), one atomic swap
    U->>B: publish FoodTruckCatalogRefreshed
    B->>H: ReadinessTracker marks ready, DataQualityLogger logs counts, MetaRecorder stores stats
  else DataSF down or bad data
    U->>B: publish CatalogRefreshFailed
    B->>H: DataQualityLogger logs error, MetaRecorder counts failure
    Note over Repo: previous catalog keeps being served
  end
```

The refresh doesn't need to know who cares about its outcome: it publishes an event, and handlers react. Adding a new reaction (a metric, an alert) means adding a handler, not changing the use case. The bus is **in-process** and synchronous, which is all a single process needs. Because the use case depends only on the `EventPublisher` port, the bus could be swapped for a real broker (Redis Streams, SNS/SQS, Kafka) if the service ever ran as several instances. The bus also isolates handlers: if one raises, the error is logged and the others still run.

### Project layout

```
src/app/
  main.py               composition root and app factory
  config.py             settings from environment variables
  logging_config.py     JSON logging with request-id context
  domain/               model.py, services.py, events.py, errors.py
  application/          ports.py, use_cases.py, event_handlers.py
  infrastructure/       datasf_client.py, datasf_source.py, acl_mapper.py, category_config.py,
                        repository.py, event_bus.py, refresher.py
  api/                  routers.py, schemas.py, deps.py, errors.py, middleware.py, health.py
config/food_categories.json   keyword map for food classification
web/                  Vite + TypeScript + Leaflet front-end
tests/                domain/, application/, infrastructure/, api/, fixtures/
```

## Design decisions and trade-offs

Every decision below came from looking at the live data (502 rows as of December 2026).

- **In memory, no database.** The dataset is about 500 rows, a few hundred KB. A linear scan with haversine distance takes well under a millisecond, so a database or spatial index would add operational cost with no measurable benefit. The repository is behind a port, so swapping in PostGIS later wouldn't touch the use cases.
- **A single uvicorn worker.** The catalog and the readiness state live in process memory. Several workers would each load and refresh their own copy. Scaling out needs a shared store first (see future work).
- **`objectid` is the identity, not `permit`.** The 502 rows have 502 distinct `objectid`s but only 191 distinct permits (and 126 applicants): one permit covers every location a vendor has applied for, and one permit appears 38 times. Each row is a separate vending location, so `FoodTruck` = one location, identified by `objectid`; `permit` is an ordinary attribute.
- **`vendor_count` and `location_count` are reported separately.** Some vendors have 20 or more locations. Counting rows would let one big vendor dominate the answer, so the primary count is distinct permits, with the location count alongside it.
- **"Operational" means APPROVED, ISSUED or REQUESTED.** Status counts are EXPIRED 338, REQUESTED 140, SUSPEND 16, APPROVED 6 and ISSUED 2. Showing only APPROVED would leave the map almost empty, and most active vendors are mid-renewal (REQUESTED). Every truck's status is returned, and `include_inactive=true` adds EXPIRED and SUSPEND. This is a product decision I'd confirm with a product owner.
- **Expiry dates are shown, not filtered on.** Many REQUESTED permits have a past `expirationdate`; filtering on it would contradict the status.
- **Rows with zero coordinates are skipped.** 37 rows have `latitude = 0` and `longitude = 0`, which means "unknown". They can't be placed on a map, so the mapper skips them, counts them by reason, and `/meta` reports the counts. Rows missing `fooditems` or `facilitytype` are kept, with category `Other` and type `Unknown`.
- **Food categories are multi-label and config-driven.** `fooditems` is messy free text ("Tacos: Burritos: Hot Dogs: and Hamburgers"). [`config/food_categories.json`](config/food_categories.json) maps 14 categories to keywords. Matching is case-insensitive, on word boundaries, and accepts simple plurals. A truck can be in several categories; no match means `Other`. The map was tuned against the real data: for example, "rice" was dropped because "Mexican rice" was landing in Asian, and "wrap" because it matched too broadly. Changing categories is a config change, not a code change.
- **Stale data beats no data.** If DataSF is down, the refresh fails, a `CatalogRefreshFailed` event is published, and the last good catalog keeps being served. `/meta` reports `degraded` and the error. Before the first successful load, the API returns 503 with `Retry-After`, and the UI shows a "loading data" message and retries.
- **Out-of-coverage is an answer, not an error.** A point in Bengaluru is a valid coordinate; there are simply no San Francisco trucks there. The response is a normal 200 with `within_coverage: false` and an explanation.
- **Periodic refresh instead of per-request calls.** Requests never wait on DataSF (cold queries take 8 to 12 s). The data changes rarely, so an hourly refresh is plenty.

## Outgoing calls to DataSF

All in [`src/app/infrastructure/datasf_client.py`](src/app/infrastructure/datasf_client.py):

- **One shared `httpx.AsyncClient`**, created at start-up and closed at shutdown, with the timeout from `HTTP_TIMEOUT_S`.
- **Retries with exponential backoff and jitter** (`base * 2^(attempt-1)` plus random jitter), up to `HTTP_MAX_RETRIES`, on timeouts, connection errors, 429 and 5xx. A `Retry-After` header (seconds or HTTP date) is honoured, capped at 30 s.
- **No retry on other 4xx** responses: they won't fix themselves, so the client fails fast with a clear message. Redirects are not followed silently; a 301 produces an error pointing at `DATASF_BASE_URL` (this is how the move from `data.sfgov.org` to `data.sf.gov` was caught).
- **Pagination-safe:** requests use `$limit`, `$offset` and `$order=objectid`, and keep paging until a short page arrives, with a hard page cap as a safety net.
- **Response validation:** the body must be a JSON list of objects; anything else is rejected as an upstream error.
- **Typed failures:** `UpstreamError` for bad responses and `UpstreamUnavailable` when retries run out. Both are `SourceUnavailable`, the application-level error the refresh use case handles.
- **Secrets stay secret:** the optional app token is sent in the `X-App-Token` header and never appears in logs (the logged URL contains only the query parameters). A test asserts this.
- **One log line per attempt:** URL, attempt number, status, error type and latency.
- **Behind a port:** use cases see a `FoodTruckSource`, never httpx, so tests inject a fake source.

## Logging and error handling

- **Structured JSON logs** to stdout (one object per line), which Render collects as-is. Every line has `timestamp`, `level`, `logger`, `message` and `request_id`, plus context fields.
- **Request ids:** a middleware accepts or generates `X-Request-ID`, stores it in a `contextvar` so every log line during that request carries it, and echoes it in the response header and in error bodies.
- **Access log:** one line per request with method, path, status and `duration_ms`. Uvicorn's and httpx's own per-request lines are turned down to avoid duplicates.
- **Data quality:** each refresh logs total, valid and skipped rows with reasons, at WARNING if more than 10% were skipped.
- **Error mapping:** the domain raises plain exceptions (`InvalidRadius`, `TruckNotFound`, ...). [`src/app/api/errors.py`](src/app/api/errors.py) is the only place that turns them into HTTP status codes, so the domain stays HTTP-free.
- **Last-resort boundary:** the middleware catches any unhandled exception, logs the stack trace, and returns a 500 `INTERNAL_ERROR` without leaking details.

## Testing

229 tests, all offline, running in about 4 seconds (`pytest -q`). Real network calls are never made: HTTP is mocked with respx, and the API tests inject a fake data source.

| Area | Tests | What they cover |
|---|---|---|
| Domain | 49 | Coordinate and radius validation, haversine against known distances, permit status rules, entity identity, classifier behaviour (multi-label, plurals, word boundaries, the "Mexican rice" case), and the purity test for the dependency rule. |
| Application | 42 | Refresh success and failure (stale data kept, events published), nearby search (radius, sorting, inactive filter, category filter, limits), the food-type summary (distinct permits versus locations, sorting), get-by-id, event handlers, coverage box. |
| Infrastructure | 67 | DataSF client (paging, retries on 503, backoff and `Retry-After`, no retry on 4xx, 301 reported, timeouts, malformed payloads, token sent but not logged), the anti-corruption mapper on 21 real captured rows, category config loading, event bus isolation, repository swap, refresher loop. |
| API | 57 | Every endpoint's happy path and response shape, 422/404/503 cases, the error format for every error code, request ids, the access log, the 500 boundary, readiness before and after the first load, static front-end serving. |
| Config and logging | 14 | Settings validation and defaults, JSON log format. |

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs three jobs on every push and pull request: `ruff check`, `ruff format --check` and `pytest`; the front-end type-check and build; and the full Docker image build.

## Deployment

- **Render**, as a Docker web service, built from this repository and deployed automatically on every push to `main`.
- **Health check:** `/health`. `/ready` additionally reports whether data has loaded.
- **One worker**, as explained above. The Dockerfile pins `--workers 1`.
- **Free-tier caveat:** the service sleeps after about 15 minutes without traffic. The first request afterwards takes up to a minute (container start plus the first DataSF load). The UI shows a loading message and retries on its own while this happens.
- Environment variables are set in the Render dashboard; none are required, because every setting has a sensible default.

## Code provenance

- **Generated by tooling:** `web/package-lock.json` (npm). No framework scaffolding was used: the Vite project was set up by hand rather than from a template, and FastAPI and uvicorn generate no code. The test fixture [`tests/fixtures/datasf_sample.json`](tests/fixtures/datasf_sample.json) is real data captured from the DataSF API.
- **Third-party at runtime:** FastAPI, pydantic, httpx and uvicorn for the back-end; Leaflet and OpenStreetMap tiles for the map.
- **Written for this project:** everything under `src/app/`, `tests/`, `web/src/`, `config/`, the Dockerfile and the CI workflow.
- **AI assistance:** I used an AI coding assistant (Cursor) for scaffolding, boilerplate and test cases, and to speed up writing the code. The architecture, domain rules, data decisions (identity by `objectid`, vendor versus location counts, operational statuses, skipping zero coordinates), the category keyword map and the trade-offs are my own decisions, made after studying the live data, and I reviewed every file.

## My experience with this stack

My production experience is mainly in Java/Spring-style services with MySQL (about 1.5 years, on airline systems). Python and FastAPI are newer to me: this project is my most structured Python back-end so far. The front-end is intentionally small; the focus of this submission is the back-end.

## Known limitations and future work

- **Keyword classification is heuristic.** It handles the real data reasonably, but phrases like "chicken" or "rice" are ambiguous on their own, and new menus may land in `Other`. A curated mapping per permit, or a small ML classifier, would do better.
- **No schedule parsing.** DataSF's `dayshours` field is mostly empty, and schedules live in per-permit PDFs, so the app can't say whether a truck is there right now.
- **Permit status is not presence.** A REQUESTED or APPROVED permit means a vendor is allowed to trade at a location, not that they're there today.
- **Single process, in-memory state.** To scale horizontally: a shared store with a spatial index (PostGIS or Redis geo), refresh as a separate scheduled job, and a real message broker for the events.
- **No caching headers** yet. Responses could carry `ETag` or `Cache-Control` tied to the refresh time.
- **No auth or rate limiting**, since the API is read-only public data. A public deployment at scale would want rate limiting at the edge.
- **Front-end tests:** the UI is type-checked and built in CI, but has no automated browser tests.

## Developer

- **Name:** Srivatsa U
- **Email:** vatsau3@gmail.com
- **GitHub:** [sri-vatsa-u](https://github.com/sri-vatsa-u)
