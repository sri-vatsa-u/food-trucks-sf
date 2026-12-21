// Typed client for the Food Trucks SF API. The types mirror src/app/api/schemas.py.

export interface Location {
  lat: number;
  lng: number;
}

export interface SearchEcho {
  center: Location;
  radius_m: number;
  include_inactive: boolean;
  within_coverage: boolean;
  coverage_message: string | null;
}

export interface FoodTypeSummary {
  category: string;
  vendor_count: number;
  location_count: number;
}

export interface FoodTypesResponse {
  search: SearchEcho;
  total_vendors: number;
  total_locations: number;
  food_types: FoodTypeSummary[];
}

export interface FoodTruck {
  id: string;
  permit: string;
  applicant: string;
  facility_type: string;
  status: string;
  is_operational: boolean;
  food_items: string;
  categories: string[];
  address: string;
  location_description: string;
  location: Location;
  expiration_date: string | null;
  schedule_url: string | null;
}

export interface NearbyFoodTruck extends FoodTruck {
  distance_m: number;
}

export interface NearbyTrucksResponse {
  search: SearchEcho & { category: string | null; limit: number };
  total_matches: number;
  returned: number;
  trucks: NearbyFoodTruck[];
}

export interface MetaResponse {
  upstream_status: "starting" | "ok" | "degraded" | "unavailable";
  last_refreshed_at: string | null;
  categories: string[];
  query_limits: {
    default_radius_m: number;
    min_radius_m: number;
    max_radius_m: number;
    default_limit: number;
    max_limit: number;
  };
}

export interface NearbyParams {
  lat: number;
  lng: number;
  radiusM: number;
  includeInactive: boolean;
}

/** An error returned by the API in its standard `{"error": {...}}` format. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId: string | null,
    readonly retryAfterS: number | null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function getJson<T>(path: string, query: Record<string, string>, signal?: AbortSignal): Promise<T> {
  const url = Object.keys(query).length ? `${path}?${new URLSearchParams(query)}` : path;
  const response = await fetch(url, { signal, headers: { Accept: "application/json" } });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = (body as { error?: { code?: string; message?: string; request_id?: string } } | null)?.error;
    const retryAfter = Number(response.headers.get("Retry-After"));
    throw new ApiError(
      response.status,
      error?.code ?? `HTTP_${response.status}`,
      error?.message ?? `Request failed with status ${response.status}`,
      error?.request_id ?? response.headers.get("X-Request-ID"),
      Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : null,
    );
  }
  return body as T;
}

function nearbyQuery(params: NearbyParams): Record<string, string> {
  return {
    lat: params.lat.toFixed(6),
    lng: params.lng.toFixed(6),
    radius_m: String(Math.round(params.radiusM)),
    include_inactive: String(params.includeInactive),
  };
}

export function getMeta(signal?: AbortSignal): Promise<MetaResponse> {
  return getJson("/api/v1/meta", {}, signal);
}

export function getFoodTypesNearby(params: NearbyParams, signal?: AbortSignal): Promise<FoodTypesResponse> {
  return getJson("/api/v1/food-types/nearby", nearbyQuery(params), signal);
}

export function getFoodTrucksNearby(
  params: NearbyParams,
  category: string | null,
  limit: number,
  signal?: AbortSignal,
): Promise<NearbyTrucksResponse> {
  const query = { ...nearbyQuery(params), limit: String(limit) };
  return getJson("/api/v1/food-trucks/nearby", category ? { ...query, category } : query, signal);
}

export function getFoodTruck(id: string, signal?: AbortSignal): Promise<FoodTruck> {
  return getJson(`/api/v1/food-trucks/${encodeURIComponent(id)}`, {}, signal);
}
