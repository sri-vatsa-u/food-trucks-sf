import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "./style.css";
import {
  ApiError,
  getFoodTrucksNearby,
  getFoodTypesNearby,
  getMeta,
  type FoodTypesResponse,
  type NearbyFoodTruck,
  type NearbyTrucksResponse,
} from "./api";

const FERRY_BUILDING = L.latLng(37.7955, -122.3937);
// Matches the API's coverage box: the dataset only lists San Francisco permits.
const SF_BOUNDS = L.latLngBounds([37.6, -123.2], [37.9, -122.3]);
const SLIDER_MIN_M = 100;
const DEBOUNCE_MS = 300;
const COLORS = { accent: "#d9480f", operational: "#2b8a3e", inactive: "#868e96" };

const $ = <T extends HTMLElement>(selector: string): T => document.querySelector<T>(selector)!;
const statusEl = $<HTMLParagraphElement>("#status");
const radiusInput = $<HTMLInputElement>("#radius");
const radiusLabel = $<HTMLOutputElement>("#radius-label");
const inactiveInput = $<HTMLInputElement>("#include-inactive");
const chipsEl = $<HTMLDivElement>("#chips");
const freshnessEl = $<HTMLSpanElement>("#freshness");
const resultsEl = $<HTMLElement>("#results");
const summaryEl = $<HTMLDivElement>("#summary");

const state = {
  point: FERRY_BUILDING,
  place: "the Ferry Building",
  radiusM: 800,
  includeInactive: false,
  category: null as string | null,
  limit: 200,
};

const map = L.map("map").setView(FERRY_BUILDING, 15);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
}).addTo(map);
const searchArea = L.circle(FERRY_BUILDING, {
  radius: state.radiusM,
  color: COLORS.accent,
  weight: 2,
  fillOpacity: 0.06,
}).addTo(map);
const searchPin = L.circleMarker(FERRY_BUILDING, {
  radius: 7,
  color: "#ffffff",
  weight: 2,
  fillColor: COLORS.accent,
  fillOpacity: 1,
}).addTo(map);
const truckLayer = L.layerGroup().addTo(map);

function setStatus(text: string, kind: "info" | "loading" | "error" = "info"): void {
  statusEl.textContent = text;
  statusEl.dataset.kind = kind;
}

function escapeHtml(text: string): string {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

function popupHtml(truck: NearbyFoodTruck): string {
  const rows: [string, string][] = [
    ["Permit", truck.permit],
    ["Type", truck.facility_type],
    ["Address", truck.address || truck.location_description],
    ["Expires", truck.expiration_date ?? "Unknown"],
    ["Distance", `${Math.round(truck.distance_m)} m`],
  ];
  const details = rows.map(([k, v]) => `<dt>${k}</dt><dd>${escapeHtml(v)}</dd>`).join("");
  const badge = truck.is_operational ? "operational" : "inactive";
  return (
    `<div class="popup-head"><strong>${escapeHtml(truck.applicant)}</strong>` +
    `<span class="badge ${badge}">${escapeHtml(truck.status)}</span></div>` +
    `<p class="popup-food">${escapeHtml(truck.food_items || "Food not listed")}</p>` +
    `<dl class="popup">${details}</dl>`
  );
}

function renderTrucks(result: NearbyTrucksResponse): void {
  truckLayer.clearLayers();
  for (const truck of result.trucks) {
    const color = truck.is_operational ? COLORS.operational : COLORS.inactive;
    L.circleMarker([truck.location.lat, truck.location.lng], {
      radius: state.category ? 7 : 6,
      color: "#ffffff",
      weight: 1.5,
      fillColor: color,
      fillOpacity: 0.9,
    })
      .bindTooltip(escapeHtml(truck.applicant), { direction: "top", offset: [0, -6] })
      .bindPopup(popupHtml(truck))
      .addTo(truckLayer);
  }
}

function chip(label: string, detail: string, category: string | null, share: number | null): HTMLButtonElement {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "chip";
  button.setAttribute("aria-pressed", String(state.category === category));
  const bar = share === null ? "" : `<span class="chip-bar" style="--share: ${share.toFixed(3)}"></span>`;
  button.innerHTML = `<span>${escapeHtml(label)}</span><small>${escapeHtml(detail)}</small>${bar}`;
  button.addEventListener("click", () => {
    state.category = state.category === category ? null : category;
    void refresh();
  });
  return button;
}

function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function renderChips(result: FoodTypesResponse): void {
  const types = [...result.food_types];
  if (state.category && !types.some((t) => t.category === state.category)) {
    types.push({ category: state.category, vendor_count: 0, location_count: 0 });
  }
  const all = `${plural(result.total_vendors, "vendor")}, ${plural(result.total_locations, "spot")}`;
  const top = Math.max(1, ...types.map((t) => t.vendor_count));
  chipsEl.replaceChildren(
    chip("All food types", all, null, null),
    ...types.map((t) =>
      chip(
        t.category,
        `${plural(t.vendor_count, "vendor")}, ${plural(t.location_count, "spot")}`,
        t.category,
        t.vendor_count / top,
      ),
    ),
  );
}

function formatRadius(radiusM: number): string {
  return radiusM >= 1000 ? `${(radiusM / 1000).toFixed(1)} km` : `${Math.round(radiusM)} m`;
}

function renderSummary(result: FoodTypesResponse): void {
  summaryEl.hidden = !result.search.within_coverage;
  $("#sum-vendors").textContent = String(result.total_vendors);
  $("#sum-vendors-label").textContent = result.total_vendors === 1 ? "vendor" : "vendors";
  $("#sum-spots").textContent = String(result.total_locations);
  $("#sum-spots-label").textContent = result.total_locations === 1 ? "spot" : "spots";
  $("#sum-where").textContent = `within ${formatRadius(state.radiusM)} of ${state.place}`;
}

function summarize(types: FoodTypesResponse, trucks: NearbyTrucksResponse): string {
  if (!types.search.within_coverage) return types.search.coverage_message ?? "Outside San Francisco.";
  if (types.total_locations === 0) return "No trucks here. Try a larger radius.";
  const shown =
    trucks.returned < trucks.total_matches ? ` Showing the nearest ${trucks.returned} of ${trucks.total_matches}.` : "";
  if (state.category) return `${plural(trucks.total_matches, "spot")} serve ${state.category}.${shown}`;
  return `${plural(types.food_types.length, "food type")} nearby.${shown}`;
}

let controller: AbortController | null = null;
let retryTimer: number | undefined;
let debounceTimer: number | undefined;
let metaLoaded = false;

async function refresh(): Promise<void> {
  controller?.abort();
  controller = new AbortController();
  const { signal } = controller;
  window.clearTimeout(retryTimer);
  const params = {
    lat: state.point.lat,
    lng: state.point.lng,
    radiusM: state.radiusM,
    includeInactive: state.includeInactive,
  };
  setStatus("Loading...", "loading");
  resultsEl.dataset.loading = "true";
  try {
    const [types, trucks] = await Promise.all([
      getFoodTypesNearby(params, signal),
      getFoodTrucksNearby(params, state.category, state.limit, signal),
    ]);
    renderSummary(types);
    renderChips(types);
    renderTrucks(trucks);
    setStatus(summarize(types, trucks));
    delete resultsEl.dataset.loading;
    if (!metaLoaded) void loadMeta();
  } catch (error) {
    if (signal.aborted) return;
    delete resultsEl.dataset.loading;
    summaryEl.hidden = true;
    if (error instanceof ApiError && error.code === "CATALOG_NOT_READY") {
      setStatus("Loading data from DataSF. This takes a few seconds after the server wakes up...", "loading");
      retryTimer = window.setTimeout(() => void refresh(), (error.retryAfterS ?? 5) * 1000);
      return;
    }
    const detail = error instanceof ApiError && error.requestId ? ` (request id ${error.requestId})` : "";
    setStatus(`Something went wrong: ${(error as Error).message}${detail}`, "error");
  }
}

function scheduleRefresh(): void {
  window.clearTimeout(debounceTimer);
  debounceTimer = window.setTimeout(() => void refresh(), DEBOUNCE_MS);
}

function setRadius(radiusM: number): void {
  state.radiusM = radiusM;
  radiusInput.value = String(radiusM);
  radiusLabel.value = formatRadius(radiusM);
  searchArea.setRadius(radiusM);
}

function moveSearchPoint(point: L.LatLng, place: string, note = "", fit = false): void {
  state.point = point;
  state.place = place;
  searchArea.setLatLng(point);
  searchPin.setLatLng(point);
  if (fit) map.fitBounds(searchArea.getBounds(), { maxZoom: 16 });
  if (note) setStatus(note, "loading");
  scheduleRefresh();
}

async function loadMeta(): Promise<void> {
  try {
    const meta = await getMeta();
    const limits = meta.query_limits;
    radiusInput.min = String(Math.max(SLIDER_MIN_M, limits.min_radius_m));
    radiusInput.max = String(limits.max_radius_m);
    state.limit = limits.max_limit;
    if (!metaLoaded && !radiusInput.dataset.touched) setRadius(limits.default_radius_m);
    if (meta.last_refreshed_at) {
      metaLoaded = true;
      freshnessEl.textContent = `Data from DataSF, refreshed ${new Date(meta.last_refreshed_at).toLocaleString()}`;
    } else {
      freshnessEl.textContent = "Data from DataSF is loading...";
    }
  } catch {
    freshnessEl.textContent = "Data from DataSF";
  }
}

function goToFerryBuilding(): void {
  moveSearchPoint(FERRY_BUILDING, "the Ferry Building", "Showing the Ferry Building. Click the map to search elsewhere.", true);
}

// `quiet` is for the automatic attempt on page load: no messages if the user is outside
// San Francisco or declines, because the Ferry Building search is already showing.
function useMyLocation(quiet: boolean): void {
  if (!("geolocation" in navigator)) {
    if (!quiet) setStatus("This browser can't share its location.", "error");
    return;
  }
  if (!quiet) setStatus("Finding your location...", "loading");
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => {
      const here = L.latLng(coords.latitude, coords.longitude);
      if (SF_BOUNDS.contains(here)) moveSearchPoint(here, "your location", "Using your location.", true);
      else if (!quiet) setStatus("Your location is outside San Francisco, so the search stays where it is.");
    },
    () => {
      if (!quiet) setStatus("Your location is unavailable or was blocked.", "error");
    },
    { timeout: 8000, maximumAge: 300_000 },
  );
}

// Search the Ferry Building straight away, then move if the browser shares a location
// inside San Francisco. The geolocation timeout only starts once permission is granted,
// so waiting for it would leave the page empty while the prompt is open.
function locateUser(): void {
  goToFerryBuilding();
  useMyLocation(true);
}

radiusInput.addEventListener("input", () => {
  radiusInput.dataset.touched = "true";
  setRadius(Number(radiusInput.value));
  scheduleRefresh();
});
inactiveInput.addEventListener("change", () => {
  state.includeInactive = inactiveInput.checked;
  void refresh();
});
map.on("click", (event: L.LeafletMouseEvent) => moveSearchPoint(event.latlng, "the selected point"));
$("#go-ferry").addEventListener("click", goToFerryBuilding);
$("#go-me").addEventListener("click", () => useMyLocation(false));

setRadius(state.radiusM);
void loadMeta().finally(locateUser);
