"""Response models: the public JSON contract, kept separate from the domain model.

The examples are real values from the dataset, so the Swagger UI at `/docs` shows what a
client will actually receive.
"""

from datetime import date, datetime

from pydantic import BaseModel, Field

from app.application.use_cases import NearbyTruck
from app.domain.model import FoodTruck, GeoPoint


class ErrorBody(BaseModel):
    code: str = Field(examples=["INVALID_RADIUS"])
    message: str = Field(examples=["radius_m must be between 50 and 5000, got 10"])
    request_id: str | None = Field(examples=["3f6c1d2e-8a4b-4c1e-9f0a-2b7d5e6c8a91"])


class ErrorResponse(BaseModel):
    error: ErrorBody


class Location(BaseModel):
    lat: float = Field(examples=[37.7955])
    lng: float = Field(examples=[-122.3937])

    @classmethod
    def from_point(cls, point: GeoPoint) -> "Location":
        return cls(lat=point.lat, lng=point.lng)


class SearchEcho(BaseModel):
    """The search that was run, after defaults were applied."""

    center: Location
    radius_m: float = Field(examples=[800])
    include_inactive: bool = Field(examples=[False])
    within_coverage: bool = Field(
        description="False when the point is outside San Francisco, the only area covered.",
        examples=[True],
    )
    coverage_message: str | None = Field(default=None, examples=[None])


class FoodTypeSummary(BaseModel):
    category: str = Field(examples=["Mexican & Latin"])
    vendor_count: int = Field(
        description="Distinct vendors (permits) offering this food type nearby.", examples=[4]
    )
    location_count: int = Field(
        description="Vending locations offering this food type nearby. One vendor may "
        "operate at several locations.",
        examples=[6],
    )


class FoodTypesResponse(BaseModel):
    search: SearchEcho
    total_vendors: int = Field(examples=[12])
    total_locations: int = Field(examples=[17])
    food_types: list[FoodTypeSummary]


class FoodTruckOut(BaseModel):
    id: str = Field(description="DataSF objectid.", examples=["1022810"])
    permit: str = Field(examples=["17MFF-0181"])
    applicant: str = Field(examples=["Bay Area Mobile Catering, Inc."])
    facility_type: str = Field(examples=["Truck"])
    status: str = Field(examples=["ISSUED"])
    is_operational: bool = Field(examples=[True])
    food_items: str = Field(examples=["Meatloaf: Grilled Cheese: Chicken Sandwich"])
    categories: list[str] = Field(examples=[["American Comfort Food", "Sandwiches & Deli"]])
    address: str = Field(examples=["101 CALIFORNIA ST"])
    location_description: str = Field(examples=["CALIFORNIA ST: DAVIS ST to FRONT ST (100 - 199)"])
    location: Location
    expiration_date: date | None = Field(examples=["2027-11-15"])
    schedule_url: str | None = Field(examples=[None])

    @classmethod
    def from_domain(cls, truck: FoodTruck) -> "FoodTruckOut":
        return cls(**_truck_fields(truck))


class NearbyFoodTruck(FoodTruckOut):
    distance_m: float = Field(
        description="Straight-line distance from the center.", examples=[312.4]
    )

    @classmethod
    def from_match(cls, match: NearbyTruck) -> "NearbyFoodTruck":
        return cls(**_truck_fields(match.truck), distance_m=round(match.distance_m, 1))


class NearbyTrucksSearch(SearchEcho):
    category: str | None = Field(default=None, examples=["Mexican & Latin"])
    limit: int = Field(examples=[50])


class NearbyTrucksResponse(BaseModel):
    search: NearbyTrucksSearch
    total_matches: int = Field(description="Matches before `limit` was applied.", examples=[17])
    returned: int = Field(examples=[17])
    trucks: list[NearbyFoodTruck]


class RefreshFailure(BaseModel):
    reason: str = Field(examples=["DataSF unavailable after 4 attempts: ConnectTimeout"])
    failed_at: datetime
    serving_stale_data: bool = Field(examples=[True])


class CatalogCounts(BaseModel):
    total_rows: int = Field(description="Rows returned by DataSF.", examples=[502])
    valid: int = Field(description="Rows that could be placed on the map.", examples=[465])
    skipped: int = Field(examples=[37])
    operational: int = Field(
        description="Valid rows with an APPROVED, ISSUED or REQUESTED permit.", examples=[131]
    )


class QueryLimitsOut(BaseModel):
    default_radius_m: int = Field(examples=[800])
    min_radius_m: int = Field(examples=[50])
    max_radius_m: int = Field(examples=[5000])
    default_limit: int = Field(examples=[50])
    max_limit: int = Field(examples=[200])


class MetaResponse(BaseModel):
    data_source: str = Field(examples=["https://data.sf.gov/resource/rqzj-sfat.json"])
    upstream_status: str = Field(
        description="starting, ok, degraded (serving stale data) or unavailable.",
        examples=["ok"],
    )
    last_refreshed_at: datetime | None
    last_refresh_duration_ms: float | None = Field(examples=[842.5])
    refresh_interval_s: int = Field(examples=[3600])
    counts: CatalogCounts | None
    skip_reasons: dict[str, int] = Field(examples=[{"missing_coordinates": 37}])
    consecutive_failures: int = Field(examples=[0])
    last_error: RefreshFailure | None
    categories: list[str]
    query_limits: QueryLimitsOut


def _truck_fields(truck: FoodTruck) -> dict:
    return {
        "id": truck.id,
        "permit": truck.permit,
        "applicant": truck.applicant,
        "facility_type": truck.facility_type,
        "status": truck.status.value,
        "is_operational": truck.is_operational,
        "food_items": truck.food_items,
        "categories": sorted(truck.categories),
        "address": truck.address,
        "location_description": truck.location_description,
        "location": Location.from_point(truck.location),
        "expiration_date": truck.expiration_date,
        "schedule_url": truck.schedule_url,
    }
