import pytest

from app.application.ports import SourceUnavailable
from app.infrastructure.datasf_client import UpstreamUnavailable
from app.infrastructure.datasf_source import DataSFFoodTruckSource


class StubClient:
    def __init__(self, rows=None, error: Exception | None = None) -> None:
        self._rows, self._error = rows, error

    async def fetch_all_rows(self):
        if self._error:
            raise self._error
        return self._rows


async def test_rows_are_mapped_through_the_anti_corruption_layer(classifier, datasf_rows):
    source = DataSFFoodTruckSource(StubClient(rows=datasf_rows), classifier)

    result = await source.fetch_snapshot()

    assert (result.total, len(result.trucks), result.skipped) == (21, 19, 2)


async def test_upstream_errors_surface_as_the_port_error(classifier):
    source = DataSFFoodTruckSource(StubClient(error=UpstreamUnavailable("down")), classifier)

    with pytest.raises(SourceUnavailable):
        await source.fetch_snapshot()
