"""Application errors shared by every domain service.

Domain and application services raise these so the HTTP layer can map them to
responses without depending on any one domain. ``field_name`` names the request
field a failure belongs to, if any.
"""

from __future__ import annotations


class AccessError(Exception):
    """Base class for service failures that map to a client error response."""

    def __init__(self, message: str, *, field_name: str | None = None) -> None:
        super().__init__(message)
        self.field_name = field_name


class NotFoundError(AccessError):
    pass


class PermissionDeniedError(AccessError):
    pass


class ConflictError(AccessError):
    pass


class InvalidInputError(AccessError):
    pass


__all__ = [
    "AccessError",
    "ConflictError",
    "InvalidInputError",
    "NotFoundError",
    "PermissionDeniedError",
]
