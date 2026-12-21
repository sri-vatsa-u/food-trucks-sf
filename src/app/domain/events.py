"""Domain events: facts about things that happened, published for other parts to react to."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True, slots=True)
class FoodTruckCatalogRefreshed:
    """A fresh catalog was loaded from the upstream source and is now being served."""

    total: int
    valid: int
    skipped: int
    refreshed_at: datetime
    duration_ms: float
    skip_reasons: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class CatalogRefreshFailed:
    """A refresh attempt failed. If `serving_stale_data`, the previous catalog is kept."""

    reason: str
    failed_at: datetime
    serving_stale_data: bool
