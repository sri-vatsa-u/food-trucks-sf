"""Domain exceptions. The API layer maps each of these to an HTTP status and error code."""


class DomainError(Exception):
    """Base class for every error raised by the domain or application layers."""


class InvalidCoordinates(DomainError):
    """A latitude or longitude is outside its valid range."""


class InvalidRadius(DomainError):
    """A search radius is not positive or is outside the configured limits."""
