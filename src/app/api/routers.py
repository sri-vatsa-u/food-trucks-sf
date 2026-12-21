"""Version 1 of the public API. Handlers only translate HTTP to use-case calls and back."""

from typing import Annotated

from fastapi import APIRouter, Path, Query, status

from app.api.deps import (
    ClassifierDep,
    FindNearbyTrucksDep,
    GetTruckByIdDep,
    MetaRecorderDep,
    RepositoryDep,
    SettingsDep,
    SummarizeFoodTypesDep,
)
from app.api.schemas import (
    CatalogCounts,
    ErrorResponse,
    FoodTruckOut,
    FoodTypesResponse,
    FoodTypeSummary,
    Location,
    MetaResponse,
    NearbyFoodTruck,
    NearbyTrucksResponse,
    NearbyTrucksSearch,
    QueryLimitsOut,
    RefreshFailure,
    SearchEcho,
)
from app.application.use_cases import NearbyQuery
from app.config import Settings

router = APIRouter(prefix="/api/v1")

Latitude = Annotated[
    float, Query(ge=-90, le=90, description="Latitude of the search center.", examples=[37.7955])
]
Longitude = Annotated[
    float,
    Query(ge=-180, le=180, description="Longitude of the search center.", examples=[-122.3937]),
]
RadiusM = Annotated[
    float | None,
    Query(
        description="Search radius in meters. Defaults to the server's DEFAULT_RADIUS_M "
        "(800 unless configured); must be within MIN_RADIUS_M and MAX_RADIUS_M.",
        examples=[800],
    ),
]
IncludeInactive = Annotated[
    bool,
    Query(
        description="Also include trucks whose permit is EXPIRED or SUSPENDED. By default only "
        "APPROVED, ISSUED and REQUESTED permits are returned."
    ),
]


def _nearby_query(
    settings: Settings, lat: float, lng: float, radius_m: float | None, include_inactive: bool
) -> NearbyQuery:
    radius = settings.default_radius_m if radius_m is None else radius_m
    return NearbyQuery(lat, lng, radius, include_inactive)


_QUERY_ERRORS = {
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": ErrorResponse,
        "description": "Invalid parameters",
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "Catalog not loaded yet",
    },
}


@router.get(
    "/food-types/nearby",
    tags=["food types"],
    summary="What types of food are available near a location",
    responses=_QUERY_ERRORS,
)
def food_types_nearby(
    summarize: SummarizeFoodTypesDep,
    settings: SettingsDep,
    lat: Latitude,
    lng: Longitude,
    radius_m: RadiusM = None,
    include_inactive: IncludeInactive = False,
) -> FoodTypesResponse:
    """Food categories offered within the radius, most vendors first.

    `vendor_count` counts distinct permits; `location_count` counts vending spots, since
    one vendor can hold a permit for several locations.
    """
    query = _nearby_query(settings, lat, lng, radius_m, include_inactive)
    result = summarize.execute(query)
    return FoodTypesResponse(
        search=SearchEcho(
            center=Location.from_point(result.center),
            radius_m=result.radius_m,
            include_inactive=include_inactive,
            within_coverage=result.within_coverage,
            coverage_message=result.coverage_message,
        ),
        total_vendors=result.total_vendors,
        total_locations=result.total_locations,
        food_types=[
            FoodTypeSummary(
                category=c.category, vendor_count=c.vendor_count, location_count=c.location_count
            )
            for c in result.food_types
        ],
    )


@router.get(
    "/food-trucks/nearby",
    tags=["food trucks"],
    summary="Food trucks near a location, closest first",
    responses=_QUERY_ERRORS,
)
def food_trucks_nearby(
    find: FindNearbyTrucksDep,
    settings: SettingsDep,
    lat: Latitude,
    lng: Longitude,
    radius_m: RadiusM = None,
    category: Annotated[
        str | None,
        Query(
            max_length=100,
            description="Only trucks in this food category (case-insensitive). See /meta.",
            examples=["Mexican & Latin"],
        ),
    ] = None,
    include_inactive: IncludeInactive = False,
    limit: Annotated[
        int | None,
        Query(description="Maximum trucks to return. Defaults to DEFAULT_LIMIT (50)."),
    ] = None,
) -> NearbyTrucksResponse:
    query = _nearby_query(settings, lat, lng, radius_m, include_inactive)
    limit = settings.default_limit if limit is None else limit
    result = find.execute(query, limit=limit, category=category)
    return NearbyTrucksResponse(
        search=NearbyTrucksSearch(
            center=Location.from_point(result.center),
            radius_m=result.radius_m,
            include_inactive=include_inactive,
            within_coverage=result.within_coverage,
            coverage_message=result.coverage_message,
            category=category,
            limit=limit,
        ),
        total_matches=result.total_matches,
        returned=len(result.trucks),
        trucks=[NearbyFoodTruck.from_match(match) for match in result.trucks],
    )


@router.get(
    "/food-trucks/{objectid}",
    tags=["food trucks"],
    summary="One food truck by its DataSF objectid",
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Unknown objectid"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "Catalog not loaded yet",
        },
    },
)
def food_truck_by_id(
    get_truck: GetTruckByIdDep,
    objectid: Annotated[str, Path(max_length=64, examples=["1022810"])],
) -> FoodTruckOut:
    return FoodTruckOut.from_domain(get_truck.execute(objectid))


@router.get("/meta", tags=["meta"], summary="Data freshness, quality and configuration")
def meta(
    settings: SettingsDep,
    recorder: MetaRecorderDep,
    repository: RepositoryDep,
    classifier: ClassifierDep,
) -> MetaResponse:
    """How fresh the data is, how many rows were usable, and the valid category names."""
    success = recorder.last_success
    failure = recorder.last_failure
    trucks = repository.all()
    return MetaResponse(
        data_source=settings.datasf_dataset_url,
        upstream_status=recorder.upstream_status,
        last_refreshed_at=success.refreshed_at if success else None,
        last_refresh_duration_ms=success.duration_ms if success else None,
        refresh_interval_s=settings.refresh_interval_s,
        counts=CatalogCounts(
            total_rows=success.total,
            valid=success.valid,
            skipped=success.skipped,
            operational=sum(1 for truck in trucks if truck.is_operational),
        )
        if success
        else None,
        skip_reasons=dict(success.skip_reasons) if success else {},
        consecutive_failures=recorder.consecutive_failures,
        last_error=RefreshFailure(
            reason=failure.reason,
            failed_at=failure.failed_at,
            serving_stale_data=failure.serving_stale_data,
        )
        if failure
        else None,
        categories=classifier.categories,
        query_limits=QueryLimitsOut(
            default_radius_m=settings.default_radius_m,
            min_radius_m=settings.min_radius_m,
            max_radius_m=settings.max_radius_m,
            default_limit=settings.default_limit,
            max_limit=settings.max_limit,
        ),
    )
