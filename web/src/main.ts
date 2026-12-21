import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "./style.css";

const FERRY_BUILDING = L.latLng(37.7955, -122.3937);
// Matches the API's coverage box: the dataset only lists San Francisco permits.
const SF_BOUNDS = L.latLngBounds([37.6, -123.2], [37.9, -122.3]);
const DEFAULT_RADIUS_M = 800;

const statusEl = document.querySelector<HTMLParagraphElement>("#status")!;

const map = L.map("map").setView(FERRY_BUILDING, 15);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
}).addTo(map);

const searchArea = L.circle(FERRY_BUILDING, {
  radius: DEFAULT_RADIUS_M,
  color: "#d9480f",
  weight: 2,
  fillOpacity: 0.06,
}).addTo(map);
const searchPin = L.circleMarker(FERRY_BUILDING, {
  radius: 7,
  color: "#ffffff",
  weight: 2,
  fillColor: "#d9480f",
  fillOpacity: 1,
}).addTo(map);

function moveSearchPoint(point: L.LatLng, note = ""): void {
  searchArea.setLatLng(point);
  searchPin.setLatLng(point);
  map.fitBounds(searchArea.getBounds(), { maxZoom: 16 });
  statusEl.textContent = `Searching near ${point.lat.toFixed(4)}, ${point.lng.toFixed(4)}. ${note}`;
}

function locateUser(): void {
  if (!("geolocation" in navigator)) {
    moveSearchPoint(FERRY_BUILDING, "Showing the Ferry Building.");
    return;
  }
  statusEl.textContent = "Finding your location...";
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => {
      const here = L.latLng(coords.latitude, coords.longitude);
      if (SF_BOUNDS.contains(here)) {
        moveSearchPoint(here, "Using your location.");
      } else {
        moveSearchPoint(FERRY_BUILDING, "You are outside San Francisco, so showing the Ferry Building.");
      }
    },
    () => moveSearchPoint(FERRY_BUILDING, "Location unavailable, so showing the Ferry Building."),
    { timeout: 8000, maximumAge: 300_000 },
  );
}

map.on("click", (event: L.LeafletMouseEvent) => moveSearchPoint(event.latlng));
locateUser();
