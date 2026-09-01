"""Shared runtime initialization for the API and independent Worker."""

from __future__ import annotations

import logging

from .config import Settings
from .errors import StartupDependencyError
from .migrations import run_migrations
from .storage import prepare_storage

logger = logging.getLogger(__name__)


def initialize_runtime_dependencies(settings: Settings) -> None:
    """Prepare storage, migrations, and required PostgreSQL capabilities."""

    prepare_storage(settings)
    if not settings.run_startup_checks:
        logger.warning(
            "Startup dependency checks are disabled for %s environment", settings.app_env
        )
        return
    try:
        result = run_migrations(settings)
        logger.info(
            "Runtime initialized: PostgreSQL %s, pgvector %s, migration %s",
            result["postgres_major"],
            result["pgvector_version"],
            result["version"],
        )
    except StartupDependencyError:
        raise
    except Exception as exc:  # pragma: no cover - defensive process boundary
        raise StartupDependencyError("required runtime initialization failed") from exc
