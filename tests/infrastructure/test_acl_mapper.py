from datetime import date

import pytest

from app.domain.model import GeoPoint, PermitStatus
from app.domain.services import OTHER_CATEGORY
from app.infrastructure.acl_mapper import (
    UNKNOWN_APPLICANT,
    UNKNOWN_FACILITY_TYPE,
    SkipReason,
    map_rows,
)


def raw_row(**overrides) -> dict:
    row = {
        "objectid": "2044435",
        "applicant": "El Alambre",
        "facilitytype": "Truck",
        "permit": "26MFF-00018",
        "status": "APPROVED",
        "fooditems": "Tacos: Burritos: Quesadillas: Tortas",
        "latitude": "37.76785244271806",
        "longitude": "-122.41610489253189",
        "address": "1800 FOLSOM ST",
        "locationdescription": "FOLSOM ST: 14TH ST to 15TH ST (1800 - 1899)",
        "expirationdate": "2027-11-15T00:00:00.000",
        "schedule": "http://bsm.sfdpw.org/schedule.pdf",
        ":@computed_region_yftq_j783": "14",
    }
    row.update(overrides)
    return {key: value for key, value in row.items() if value is not None}


def map_one(row: dict, classifier):
    result = map_rows([row], classifier)
    return result.trucks[0] if result.trucks else None, result


def test_maps_a_complete_row(classifier):
    truck, _ = map_one(raw_row(), classifier)

    assert truck.id == "2044435"
    assert truck.permit == "26MFF-00018"
    assert truck.status is PermitStatus.APPROVED
    assert truck.location == GeoPoint(37.76785244271806, -122.41610489253189)
    assert truck.expiration_date == date(2027, 11, 15)
    assert truck.categories == {"Mexican & Latin"}
    assert truck.schedule_url == "http://bsm.sfdpw.org/schedule.pdf"


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [("0", "0"), ("0.0", "-122.4"), (None, None), ("", ""), ("abc", "-122.4")],
)
def test_rows_without_usable_coordinates_are_skipped(classifier, latitude, longitude):
    truck, result = map_one(raw_row(latitude=latitude, longitude=longitude), classifier)

    assert truck is None
    assert result.skip_reasons == {SkipReason.MISSING_COORDINATES: 1}


def test_out_of_range_coordinates_are_skipped(classifier):
    _, result = map_one(raw_row(latitude="137.7"), classifier)

    assert result.skip_reasons == {SkipReason.INVALID_COORDINATES: 1}


def test_rows_without_id_or_not_objects_are_skipped(classifier):
    result = map_rows([raw_row(objectid=None), raw_row(objectid=" "), "not-a-row"], classifier)

    assert result.trucks == []
    assert result.skip_reasons == {SkipReason.MISSING_ID: 2, SkipReason.MALFORMED_ROW: 1}


def test_duplicate_ids_keep_the_first_row(classifier):
    result = map_rows([raw_row(), raw_row(applicant="Someone else")], classifier)

    assert [truck.applicant for truck in result.trucks] == ["El Alambre"]
    assert result.skip_reasons == {SkipReason.DUPLICATE_ID: 1}


def test_missing_optional_fields_get_safe_defaults(classifier):
    truck, _ = map_one(
        raw_row(
            fooditems=None,
            facilitytype=None,
            applicant=None,
            address=None,
            locationdescription=None,
            expirationdate=None,
            schedule=None,
        ),
        classifier,
    )

    assert truck.food_items == ""
    assert truck.categories == {OTHER_CATEGORY}
    assert truck.facility_type == UNKNOWN_FACILITY_TYPE
    assert truck.applicant == UNKNOWN_APPLICANT
    assert truck.address == ""
    assert truck.expiration_date is None
    assert truck.schedule_url is None


@pytest.mark.parametrize(
    ("raw_status", "expected"),
    [
        ("REQUESTED", PermitStatus.REQUESTED),
        ("expired", PermitStatus.EXPIRED),
        ("", PermitStatus.UNKNOWN),
        ("REVOKED", PermitStatus.UNKNOWN),
    ],
)
def test_status_is_normalised(classifier, raw_status, expected):
    truck, _ = map_one(raw_row(status=raw_status), classifier)

    assert truck.status is expected


def test_unparseable_expiration_date_becomes_none(classifier):
    truck, _ = map_one(raw_row(expirationdate="next tuesday"), classifier)

    assert truck.expiration_date is None


def test_real_sample_maps_to_expected_counts(classifier, datasf_rows):
    result = map_rows(datasf_rows, classifier)

    assert result.total == 21
    assert len(result.trucks) == 19
    assert result.skip_reasons == {SkipReason.MISSING_COORDINATES: 2}


def test_real_rows_sharing_a_permit_become_distinct_trucks(classifier, datasf_rows):
    trucks = [t for t in map_rows(datasf_rows, classifier).trucks if t.permit == "17MFF-0094"]

    assert len(trucks) == 4
    assert len({truck.id for truck in trucks}) == 4
    assert len({truck.location for truck in trucks}) == 4


def test_real_sample_covers_every_status(classifier, datasf_rows):
    statuses = {truck.status for truck in map_rows(datasf_rows, classifier).trucks}

    assert statuses == {
        PermitStatus.APPROVED,
        PermitStatus.ISSUED,
        PermitStatus.REQUESTED,
        PermitStatus.EXPIRED,
        PermitStatus.SUSPEND,
    }
