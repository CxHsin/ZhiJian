"""Safe errors used at the process and public API boundaries."""

from __future__ import annotations

from dataclasses import dataclass


class DependencyUnavailable(RuntimeError):
    """A required runtime dependency is unavailable or incompatible."""


class StartupDependencyError(DependencyUnavailable):
    """A fatal dependency problem found during application startup."""


@dataclass
class PublicApiError(Exception):
    """An error safe to return from the HTTP API without internal details."""

    status_code: int
    code: str
    message: str

    def __str__(self) -> str:
        return self.message
