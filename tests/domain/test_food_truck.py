from dataclasses import replace

import pytest

from app.domain.model import FoodTruck, GeoPoint, PermitStatus


def make_truck(**overrides) -> FoodTruck:
    defaults = {
        "id": "1",
        "permit": "26MFF-00001",
        "applicant": "Tacos El Primo",
        "facility_type": "Truck",
        "status": PermitStatus.REQUESTED,
        "location": GeoPoint(37.7955, -122.3937),
        "food_items": "Tacos: burritos",
    }
    return FoodTruck(**{**defaults, **overrides})


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (PermitStatus.APPROVED, True),
        (PermitStatus.ISSUED, True),
        (PermitStatus.REQUESTED, True),
        (PermitStatus.EXPIRED, False),
        (PermitStatus.SUSPEND, False),
        (PermitStatus.UNKNOWN, False),
    ],
)
def test_permit_status_operational_rule(status, expected):
    assert status.is_operational is expected
    assert make_truck(status=status).is_operational is expected


def test_trucks_with_the_same_id_are_the_same_entity():
    original = make_truck()
    updated = replace(original, status=PermitStatus.EXPIRED, food_items="Ice cream")

    assert original == updated
    assert len({original, updated}) == 1


def test_trucks_sharing_a_permit_are_different_entities():
    first = make_truck(id="1", location=GeoPoint(37.79, -122.40))
    second = make_truck(id="2", location=GeoPoint(37.78, -122.41))

    assert first.permit == second.permit
    assert first != second
    assert len({first, second}) == 2


def test_truck_is_immutable():
    with pytest.raises(AttributeError):
        make_truck().status = PermitStatus.EXPIRED  # type: ignore[misc]
