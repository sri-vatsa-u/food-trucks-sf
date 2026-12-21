from app.infrastructure.repository import InMemoryFoodTruckRepository
from fakes import make_truck


def test_starts_empty_and_not_loaded():
    repository = InMemoryFoodTruckRepository()

    assert repository.is_loaded is False
    assert repository.all() == ()
    assert repository.get("1") is None


def test_replace_all_loads_trucks_and_indexes_them_by_id():
    repository = InMemoryFoodTruckRepository()

    repository.replace_all([make_truck("1"), make_truck("2")])

    assert repository.is_loaded is True
    assert [t.id for t in repository.all()] == ["1", "2"]
    assert repository.get("2").applicant == "Vendor 2"
    assert repository.get("3") is None


def test_replace_all_swaps_the_whole_catalog():
    repository = InMemoryFoodTruckRepository()
    repository.replace_all([make_truck("1"), make_truck("2")])
    before = repository.all()

    repository.replace_all([make_truck("3")])

    assert [t.id for t in repository.all()] == ["3"]
    assert repository.get("1") is None
    assert [t.id for t in before] == ["1", "2"]


def test_an_empty_catalog_still_counts_as_loaded():
    repository = InMemoryFoodTruckRepository()

    repository.replace_all([])

    assert repository.is_loaded is True
