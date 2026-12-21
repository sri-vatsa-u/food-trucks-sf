"""Background task that keeps the catalog fresh by running `RefreshCatalog` periodically."""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)


class CatalogRefresher:
    """Refreshes immediately on start, then every `interval_s` seconds until stopped.

    Start-up does not wait for the first load: the process becomes live at once and
    reports ready (via `/ready`) when the first refresh succeeds.
    """

    def __init__(self, refresh: Callable[[], Awaitable[bool]], interval_s: float) -> None:
        self._refresh = refresh
        self._interval_s = interval_s
        self._task: asyncio.Task[None] | None = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if not self.is_running:
            self._task = asyncio.create_task(self._run(), name="catalog-refresher")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def _run(self) -> None:
        while True:
            try:
                await self._refresh()
            except Exception:
                # RefreshCatalog handles expected upstream failures itself; anything that
                # reaches here is a bug, which must not kill the refresh loop.
                logger.exception("unexpected error during catalog refresh")
            await asyncio.sleep(self._interval_s)
