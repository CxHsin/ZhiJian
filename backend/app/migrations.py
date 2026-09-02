"""Small, dependency-light migration runner for the initial runtime schema."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .config import Settings
from .errors import DependencyUnavailable, StartupDependencyError

logger = logging.getLogger(__name__)


def _connect(settings: Settings) -> Any:
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover - exercised in a broken install
        raise DependencyUnavailable(
            "psycopg is not installed; install backend dependencies before starting the API"
        ) from exc

    try:
        return psycopg.connect(
            settings.database_url,
            connect_timeout=int(settings.db_connect_timeout_seconds),
        )
    except psycopg.Error as exc:
        raise DependencyUnavailable(
            "PostgreSQL is unavailable; verify DATABASE_URL and that PostgreSQL 16 is running"
        ) from exc


def _server_major(connection: Any) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('server_version_num')::integer")
        server_version_num = int(cursor.fetchone()[0])
    return server_version_num // 10000


def _vector_version(connection: Any) -> str | None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        row = cursor.fetchone()
    return None if row is None else str(row[0])


def _migration_files(directory: Path) -> list[Path]:
    return sorted(path for path in directory.glob("*.sql") if path.is_file())


def run_migrations(settings: Settings) -> dict[str, object]:
    """Apply migrations and require PostgreSQL 16 with pgvector enabled."""

    migration_dir = Path(settings.migrations_dir)
    if not migration_dir.is_dir():
        raise StartupDependencyError(f"migration directory is missing: {migration_dir}")
    files = _migration_files(migration_dir)
    if not files:
        raise StartupDependencyError(f"no SQL migrations found in {migration_dir}")

    connection: Any | None = None
    try:
        connection = _connect(settings)
        with connection:
            major = _server_major(connection)
            if major != 16:
                raise StartupDependencyError(
                    f"PostgreSQL 16 is required; connected server major version is {major}"
                )

            # API and Worker start together in Compose. Serialize migration work so
            # both processes cannot race on the same migration version.
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_lock(hashtext('zhijian:app-migrations'))")

            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS app_schema_migrations (
                        version text PRIMARY KEY,
                        applied_at timestamptz NOT NULL DEFAULT now()
                    )
                    """
                )
                cursor.execute("SELECT version FROM app_schema_migrations")
                applied = {str(row[0]) for row in cursor.fetchall()}

            for path in files:
                version = path.stem
                if version in applied:
                    continue
                sql = path.read_text(encoding="utf-8")
                with connection.transaction():
                    with connection.cursor() as cursor:
                        cursor.execute(sql)
                        cursor.execute(
                            "INSERT INTO app_schema_migrations (version) VALUES (%s)",
                            (version,),
                        )
                logger.info("Applied migration %s", version)

            vector_version = _vector_version(connection)
            if vector_version is None:
                raise StartupDependencyError(
                    "pgvector is required but the PostgreSQL vector extension is unavailable"
                )
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT version FROM app_schema_migrations ORDER BY version DESC LIMIT 1"
                )
                latest = str(cursor.fetchone()[0])
                cursor.execute("SELECT pg_advisory_unlock(hashtext('zhijian:app-migrations'))")
            return {
                "status": "ok",
                "postgres_major": major,
                "pgvector_version": vector_version,
                "version": latest,
            }
    except StartupDependencyError:
        raise
    except DependencyUnavailable:
        raise
    except Exception as exc:
        message = str(exc).lower()
        if "vector" in message or "extension" in message:
            raise StartupDependencyError(
                "pgvector is required but is not available in the PostgreSQL server image"
            ) from exc
        raise StartupDependencyError(
            "database migration failed; verify PostgreSQL 16 is reachable and writable"
        ) from exc
    finally:
        if connection is not None:
            connection.close()


def check_database(settings: Settings) -> dict[str, object]:
    """Probe database readiness without exposing provider/database raw errors."""

    connection: Any | None = None
    try:
        connection = _connect(settings)
        with connection:
            major = _server_major(connection)
            vector_version = _vector_version(connection)
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.app_schema_migrations')")
                migrations_table = cursor.fetchone()[0]
                cursor.execute("SELECT 1")
            if major != 16:
                return {"status": "error", "message": "PostgreSQL 16 is required"}
            if vector_version is None:
                return {"status": "error", "message": "pgvector extension is required"}
            if migrations_table is None:
                return {"status": "error", "message": "database migrations have not been applied"}
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT version FROM app_schema_migrations "
                    "ORDER BY version DESC LIMIT 1"
                )
                migration_version = cursor.fetchone()[0]
            return {
                "status": "ok",
                "postgres_major": major,
                "pgvector_version": vector_version,
                "migrations": "applied",
                "migration_version": str(migration_version),
            }
    except DependencyUnavailable as exc:
        return {"status": "error", "message": str(exc)}
    except Exception:
        return {"status": "error", "message": "PostgreSQL readiness probe failed"}
    finally:
        if connection is not None:
            connection.close()
