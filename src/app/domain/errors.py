"""Domain exceptions. The API layer maps each of these to an HTTP status and error code."""

from collections.abc import Iterable


class DomainError(Exception):
    """Base class for every error raised by the domain or application layers."""


class InvalidCoordinates(DomainError):
    """A latitude or longitude is outside its valid range."""


class InvalidRadius(DomainError):
    """A search radius is not positive or is outside the configured limits."""


class InvalidLimit(DomainError):
    """A result limit is outside the configured range."""


class UnknownCategory(DomainError):
    """A category filter does not match any known food category."""

    def __init__(self, category: str, valid_categories: Iterable[str]) -> None:
        self.category = category
        self.valid_categories = list(valid_categories)
        super().__init__(
            f"Unknown category {category!r}. Valid categories: {', '.join(self.valid_categories)}"
        )


class TruckNotFound(DomainError):
    """No food truck exists with the requested id."""

    def __init__(self, truck_id: str) -> None:
        self.truck_id = truck_id
        super().__init__(f"No food truck found with id {truck_id!r}")


class CatalogNotReady(DomainError):
    """The catalog has not been loaded yet, so queries cannot be answered."""

    def __init__(self) -> None:
        super().__init__("The food truck catalog has not been loaded yet. Try again shortly.")
