import asyncio

from app.infrastructure.refresher import CatalogRefresher


class CountingRefresh:
    def __init__(self, fail_on: set[int] | None = None) -> None:
        self.calls = 0
        self.fail_on = fail_on or set()
        self.called = asyncio.Event()

    async def __call__(self) -> bool:
        self.calls += 1
        self.called.set()
        if self.calls in self.fail_on:
            raise RuntimeError("unexpected bug")
        return True


async def wait_for_calls(refresh: CountingRefresh, count: int) -> None:
    async def poll() -> None:
        while refresh.calls < count:
            await asyncio.sleep(0.005)

    await asyncio.wait_for(poll(), timeout=2)


async def test_refreshes_immediately_on_start():
    refresh = CountingRefresh()
    refresher = CatalogRefresher(refresh, interval_s=3600)

    refresher.start()
    await asyncio.wait_for(refresh.called.wait(), timeout=2)
    await refresher.stop()

    assert refresh.calls == 1


async def test_refreshes_repeatedly_on_the_interval():
    refresh = CountingRefresh()
    refresher = CatalogRefresher(refresh, interval_s=0.01)

    refresher.start()
    await wait_for_calls(refresh, 3)
    await refresher.stop()

    assert refresh.calls >= 3


async def test_unexpected_errors_are_logged_and_the_loop_continues(caplog):
    refresh = CountingRefresh(fail_on={1})
    refresher = CatalogRefresher(refresh, interval_s=0.01)

    refresher.start()
    await wait_for_calls(refresh, 2)
    await refresher.stop()

    assert any(r.getMessage() == "unexpected error during catalog refresh" for r in caplog.records)


async def test_stop_cancels_the_task_and_is_idempotent():
    refresher = CatalogRefresher(CountingRefresh(), interval_s=3600)

    refresher.start()
    assert refresher.is_running
    await refresher.stop()
    await refresher.stop()

    assert not refresher.is_running


async def test_start_twice_does_not_create_a_second_loop():
    refresh = CountingRefresh()
    refresher = CatalogRefresher(refresh, interval_s=3600)

    refresher.start()
    refresher.start()
    await asyncio.wait_for(refresh.called.wait(), timeout=2)
    await asyncio.sleep(0.02)
    await refresher.stop()

    assert refresh.calls == 1
