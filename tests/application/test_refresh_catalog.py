from app.application.use_cases import RefreshCatalog
from app.domain.events import CatalogRefreshFailed, FoodTruckCatalogRefreshed
from fakes import (
    FIXED_NOW,
    FakeRepository,
    FakeSource,
    RecordingPublisher,
    SourceUnavailable,
    make_truck,
    snapshot,
)


def build(source, repository=None):
    repository = repository or FakeRepository()
    publisher = RecordingPublisher()
    use_case = RefreshCatalog(source, repository, publisher, clock=lambda: FIXED_NOW)
    return use_case, repository, publisher


async def test_successful_refresh_stores_trucks_and_publishes_counts():
    source = FakeSource(snapshot(make_truck("1"), make_truck("2"), missing_coordinates=3))
    use_case, repository, publisher = build(source)

    assert await use_case.execute() is True

    assert [t.id for t in repository.all()] == ["1", "2"]
    (event,) = publisher.events
    assert isinstance(event, FoodTruckCatalogRefreshed)
    assert (event.total, event.valid, event.skipped) == (5, 2, 3)
    assert event.skip_reasons == {"missing_coordinates": 3}
    assert event.refreshed_at == FIXED_NOW
    assert event.duration_ms >= 0


async def test_failure_keeps_previous_catalog_and_reports_stale_data():
    repository = FakeRepository([make_truck("old")])
    use_case, _, publisher = build(FakeSource(SourceUnavailable("DataSF down")), repository)

    assert await use_case.execute() is False

    assert [t.id for t in repository.all()] == ["old"]
    (event,) = publisher.events
    assert isinstance(event, CatalogRefreshFailed)
    assert event.reason == "DataSF down"
    assert event.serving_stale_data is True
    assert event.failed_at == FIXED_NOW


async def test_failure_before_first_load_reports_no_stale_data():
    use_case, repository, publisher = build(FakeSource(SourceUnavailable("DataSF down")))

    assert await use_case.execute() is False

    assert repository.is_loaded is False
    assert publisher.events[0].serving_stale_data is False


async def test_empty_snapshot_is_treated_as_a_failure():
    repository = FakeRepository([make_truck("old")])
    use_case, _, publisher = build(FakeSource(snapshot(missing_coordinates=10)), repository)

    assert await use_case.execute() is False

    assert [t.id for t in repository.all()] == ["old"]
    assert isinstance(publisher.events[0], CatalogRefreshFailed)
