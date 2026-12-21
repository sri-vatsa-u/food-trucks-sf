import logging

from app.application.event_handlers import DataQualityLogger, MetaRecorder, ReadinessTracker
from app.domain.events import CatalogRefreshFailed, FoodTruckCatalogRefreshed
from fakes import FIXED_NOW


def refreshed(total: int = 502, skipped: int = 37) -> FoodTruckCatalogRefreshed:
    return FoodTruckCatalogRefreshed(
        total=total,
        valid=total - skipped,
        skipped=skipped,
        refreshed_at=FIXED_NOW,
        duration_ms=120.0,
        skip_reasons={"missing_coordinates": skipped},
    )


def failed(stale: bool = True) -> CatalogRefreshFailed:
    return CatalogRefreshFailed(reason="DataSF down", failed_at=FIXED_NOW, serving_stale_data=stale)


def test_readiness_flips_on_first_successful_refresh():
    tracker = ReadinessTracker()
    assert tracker.is_ready is False

    tracker.on_catalog_refreshed(refreshed())

    assert tracker.is_ready is True


def test_data_quality_logs_info_for_normal_skip_ratio(caplog):
    caplog.set_level(logging.INFO, logger="app.application.event_handlers")

    DataQualityLogger().on_catalog_refreshed(refreshed(total=502, skipped=37))

    (record,) = caplog.records
    assert record.levelno == logging.INFO
    assert record.skipped_ratio == 0.074
    assert record.skip_reasons == {"missing_coordinates": 37}


def test_data_quality_warns_when_too_many_rows_are_skipped(caplog):
    caplog.set_level(logging.INFO, logger="app.application.event_handlers")

    DataQualityLogger().on_catalog_refreshed(refreshed(total=100, skipped=11))

    assert caplog.records[0].levelno == logging.WARNING


def test_data_quality_logs_failures_as_errors(caplog):
    DataQualityLogger().on_refresh_failed(failed())

    (record,) = caplog.records
    assert record.levelno == logging.ERROR
    assert record.serving_stale_data is True


def test_meta_recorder_tracks_upstream_status():
    meta = MetaRecorder()
    assert meta.upstream_status == "starting"

    meta.on_refresh_failed(failed(stale=False))
    assert meta.upstream_status == "unavailable"

    meta.on_catalog_refreshed(refreshed())
    assert meta.upstream_status == "ok"
    assert meta.last_success.valid == 465

    meta.on_refresh_failed(failed())
    meta.on_refresh_failed(failed())
    assert meta.upstream_status == "degraded"
    assert meta.consecutive_failures == 2

    meta.on_catalog_refreshed(refreshed())
    assert meta.upstream_status == "ok"
    assert meta.consecutive_failures == 0
    assert meta.last_failure is not None
