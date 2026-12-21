"""Anti-corruption layer: translates raw DataSF rows into clean domain `FoodTruck`s.

This is the only module that knows DataSF's wire format: every value is a string,
coordinates of "0" mean "unknown", optional fields are simply absent, and status and
date formats are DataSF's own. Nothing outside this module ever sees a raw row.
"""

import logging
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from app.domain.errors import InvalidCoordinates
from app.domain.model import FoodTruck, GeoPoint, PermitStatus
from app.domain.services import FoodCategoryClassifier

logger = logging.getLogger(__name__)

UNKNOWN_FACILITY_TYPE = "Unknown"
UNKNOWN_APPLICANT = "Unknown vendor"


class SkipReason:
    MALFORMED_ROW = "malformed_row"
    MISSING_ID = "missing_id"
    DUPLICATE_ID = "duplicate_id"
    MISSING_COORDINATES = "missing_coordinates"
    INVALID_COORDINATES = "invalid_coordinates"


@dataclass(frozen=True)
class MappingResult:
    trucks: list[FoodTruck]
    skip_reasons: Counter[str] = field(default_factory=Counter)

    @property
    def skipped(self) -> int:
        return sum(self.skip_reasons.values())

    @property
    def total(self) -> int:
        return len(self.trucks) + self.skipped


class _SkipRow(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def map_rows(rows: Iterable[Any], classifier: FoodCategoryClassifier) -> MappingResult:
    """Map every row, skipping (and counting) rows that cannot be placed on a map."""
    trucks: list[FoodTruck] = []
    skip_reasons: Counter[str] = Counter()
    seen_ids: set[str] = set()

    for raw in rows:
        try:
            truck = map_row(raw, classifier)
            if truck.id in seen_ids:
                raise _SkipRow(SkipReason.DUPLICATE_ID)
        except _SkipRow as skip:
            skip_reasons[skip.reason] += 1
            object_id = raw.get("objectid") if isinstance(raw, Mapping) else None
            logger.debug("skipped DataSF row", extra={"objectid": object_id, "reason": skip.reason})
            continue
        seen_ids.add(truck.id)
        trucks.append(truck)

    return MappingResult(trucks=trucks, skip_reasons=skip_reasons)


def map_row(raw: Any, classifier: FoodCategoryClassifier) -> FoodTruck:
    if not isinstance(raw, Mapping):
        raise _SkipRow(SkipReason.MALFORMED_ROW)

    truck_id = _text(raw, "objectid")
    if not truck_id:
        raise _SkipRow(SkipReason.MISSING_ID)

    food_items = _text(raw, "fooditems")
    return FoodTruck(
        id=truck_id,
        permit=_text(raw, "permit"),
        applicant=_text(raw, "applicant") or UNKNOWN_APPLICANT,
        facility_type=_text(raw, "facilitytype") or UNKNOWN_FACILITY_TYPE,
        status=_status(raw),
        location=_location(raw),
        food_items=food_items,
        address=_text(raw, "address"),
        location_description=_text(raw, "locationdescription"),
        expiration_date=_date(raw, "expirationdate"),
        schedule_url=_text(raw, "schedule") or None,
        categories=classifier.classify(food_items),
    )


def _text(raw: Mapping[str, Any], key: str) -> str:
    value = raw.get(key)
    return str(value).strip() if value is not None else ""


def _status(raw: Mapping[str, Any]) -> PermitStatus:
    try:
        return PermitStatus(_text(raw, "status").upper())
    except ValueError:
        return PermitStatus.UNKNOWN


def _location(raw: Mapping[str, Any]) -> GeoPoint:
    try:
        lat = float(_text(raw, "latitude"))
        lng = float(_text(raw, "longitude"))
    except ValueError as exc:
        raise _SkipRow(SkipReason.MISSING_COORDINATES) from exc
    # DataSF uses 0 for "not geocoded"; no San Francisco location sits on either zero line.
    if lat == 0 or lng == 0:
        raise _SkipRow(SkipReason.MISSING_COORDINATES)
    try:
        return GeoPoint(lat, lng)
    except InvalidCoordinates as exc:
        raise _SkipRow(SkipReason.INVALID_COORDINATES) from exc


def _date(raw: Mapping[str, Any], key: str) -> date | None:
    value = _text(raw, key)
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).date()
    except ValueError:
        return None
