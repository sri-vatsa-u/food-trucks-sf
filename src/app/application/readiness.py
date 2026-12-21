"""Tracks whether the service has loaded its first catalog and can answer queries."""


class ReadinessTracker:
    def __init__(self) -> None:
        self._ready = False

    @property
    def is_ready(self) -> bool:
        return self._ready

    def mark_ready(self) -> None:
        self._ready = True
