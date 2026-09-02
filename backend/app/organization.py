"""User-owned categories and tags used to organize formal notes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from threading import RLock
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import Settings
from .errors import PublicApiError


class CategoryNotFound(PublicApiError):
    def __init__(self) -> None:
        super().__init__(404, "CATEGORY_NOT_FOUND", "the requested category was not found")


class TagNotFound(PublicApiError):
    def __init__(self) -> None:
        super().__init__(404, "TAG_NOT_FOUND", "the requested tag was not found")


class TagNameAlreadyExists(PublicApiError):
    def __init__(self) -> None:
        super().__init__(409, "TAG_NAME_ALREADY_EXISTS", "a tag with this name already exists")


class OrganizationNameInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("name cannot be blank")
        return normalized


@dataclass(frozen=True)
class Category:
    id: UUID
    owner_id: UUID
    name: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class Tag:
    id: UUID
    owner_id: UUID
    name: str
    created_at: datetime
    updated_at: datetime


class CategoryStore(Protocol):
    def list_for_owner(self, owner_id: UUID) -> list[Category]: ...

    def get_for_owner(self, category_id: UUID, owner_id: UUID) -> Category | None: ...

    def create_for_owner(self, owner_id: UUID, name: str) -> Category: ...

    def update_for_owner(self, category_id: UUID, owner_id: UUID, name: str) -> Category | None: ...

    def delete_for_owner(self, category_id: UUID, owner_id: UUID) -> bool: ...


class TagStore(Protocol):
    def list_for_owner(self, owner_id: UUID) -> list[Tag]: ...

    def get_for_owner(self, tag_id: UUID, owner_id: UUID) -> Tag | None: ...

    def create_for_owner(self, owner_id: UUID, name: str) -> Tag: ...

    def update_for_owner(self, tag_id: UUID, owner_id: UUID, name: str) -> Tag | None: ...

    def delete_for_owner(self, tag_id: UUID, owner_id: UUID) -> bool: ...


def _normalize_name(name: str) -> str:
    normalized = name.strip()
    if not normalized:
        raise ValueError("name cannot be blank")
    return normalized


class InMemoryCategoryStore:
    def __init__(self) -> None:
        self._lock = RLock()
        self._categories: dict[UUID, Category] = {}

    def list_for_owner(self, owner_id: UUID) -> list[Category]:
        with self._lock:
            values = [item for item in self._categories.values() if item.owner_id == owner_id]
        return sorted(
            values,
            key=lambda item: (item.created_at, item.name.casefold(), str(item.id)),
        )

    def get_for_owner(self, category_id: UUID, owner_id: UUID) -> Category | None:
        with self._lock:
            item = self._categories.get(category_id)
            return item if item is not None and item.owner_id == owner_id else None

    def create_for_owner(self, owner_id: UUID, name: str) -> Category:
        normalized = _normalize_name(name)
        with self._lock:
            now = datetime.now(UTC)
            item = Category(uuid4(), owner_id, normalized, now, now)
            self._categories[item.id] = item
            return item

    def update_for_owner(self, category_id: UUID, owner_id: UUID, name: str) -> Category | None:
        normalized = _normalize_name(name)
        with self._lock:
            current = self._categories.get(category_id)
            if current is None or current.owner_id != owner_id:
                return None
            updated = Category(
                current.id,
                current.owner_id,
                normalized,
                current.created_at,
                datetime.now(UTC),
            )
            self._categories[category_id] = updated
            return updated

    def delete_for_owner(self, category_id: UUID, owner_id: UUID) -> bool:
        with self._lock:
            current = self._categories.get(category_id)
            if current is None or current.owner_id != owner_id:
                return False
            del self._categories[category_id]
            return True


class InMemoryTagStore:
    def __init__(self) -> None:
        self._lock = RLock()
        self._tags: dict[UUID, Tag] = {}

    def list_for_owner(self, owner_id: UUID) -> list[Tag]:
        with self._lock:
            values = [item for item in self._tags.values() if item.owner_id == owner_id]
        return sorted(
            values,
            key=lambda item: (item.created_at, item.name.casefold(), str(item.id)),
        )

    def get_for_owner(self, tag_id: UUID, owner_id: UUID) -> Tag | None:
        with self._lock:
            item = self._tags.get(tag_id)
            return item if item is not None and item.owner_id == owner_id else None

    def create_for_owner(self, owner_id: UUID, name: str) -> Tag:
        normalized = _normalize_name(name)
        with self._lock:
            if any(
                item.owner_id == owner_id and item.name == normalized
                for item in self._tags.values()
            ):
                raise TagNameAlreadyExists()
            now = datetime.now(UTC)
            item = Tag(uuid4(), owner_id, normalized, now, now)
            self._tags[item.id] = item
            return item

    def update_for_owner(self, tag_id: UUID, owner_id: UUID, name: str) -> Tag | None:
        normalized = _normalize_name(name)
        with self._lock:
            current = self._tags.get(tag_id)
            if current is None or current.owner_id != owner_id:
                return None
            if any(
                item.id != tag_id and item.owner_id == owner_id and item.name == normalized
                for item in self._tags.values()
            ):
                raise TagNameAlreadyExists()
            updated = Tag(
                current.id,
                current.owner_id,
                normalized,
                current.created_at,
                datetime.now(UTC),
            )
            self._tags[tag_id] = updated
            return updated

    def delete_for_owner(self, tag_id: UUID, owner_id: UUID) -> bool:
        with self._lock:
            current = self._tags.get(tag_id)
            if current is None or current.owner_id != owner_id:
                return False
            del self._tags[tag_id]
            return True


class InMemoryOrganizationStore:
    """Shared deterministic store for categories, tags, and note assignments."""

    def __init__(self) -> None:
        self.categories = InMemoryCategoryStore()
        self.tags = InMemoryTagStore()


class PostgresOrganizationStore:
    """Container for PostgreSQL category and tag stores."""

    def __init__(self, settings: Settings) -> None:
        self.categories = PostgresCategoryStore(settings)
        self.tags = PostgresTagStore(settings)


class _PostgresOrganizationStore:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _connect(self):
        try:
            import psycopg
        except ImportError as exc:  # pragma: no cover - broken installation boundary
            raise RuntimeError("database driver is unavailable") from exc
        return psycopg.connect(
            self._settings.database_url,
            connect_timeout=int(self._settings.db_connect_timeout_seconds),
        )


class PostgresCategoryStore(_PostgresOrganizationStore):
    @staticmethod
    def _item(row: tuple[object, ...]) -> Category:
        return Category(UUID(str(row[0])), UUID(str(row[1])), str(row[2]), row[3], row[4])

    def list_for_owner(self, owner_id: UUID) -> list[Category]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, user_id, name, created_at, updated_at
                    FROM app_categories
                    WHERE user_id = %s
                    ORDER BY created_at ASC, name ASC, id ASC
                    """,
                    (owner_id,),
                )
                return [self._item(row) for row in cursor.fetchall()]

    def get_for_owner(self, category_id: UUID, owner_id: UUID) -> Category | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, user_id, name, created_at, updated_at
                    FROM app_categories WHERE id = %s AND user_id = %s
                    """,
                    (category_id, owner_id),
                )
                row = cursor.fetchone()
        return None if row is None else self._item(row)

    def create_for_owner(self, owner_id: UUID, name: str) -> Category:
        normalized = _normalize_name(name)
        category_id = uuid4()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO app_categories (id, user_id, name)
                    VALUES (%s, %s, %s)
                    RETURNING id, user_id, name, created_at, updated_at
                    """,
                    (category_id, owner_id, normalized),
                )
                return self._item(cursor.fetchone())

    def update_for_owner(self, category_id: UUID, owner_id: UUID, name: str) -> Category | None:
        normalized = _normalize_name(name)
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE app_categories
                    SET name = %s, updated_at = now()
                    WHERE id = %s AND user_id = %s
                    RETURNING id, user_id, name, created_at, updated_at
                    """,
                    (normalized, category_id, owner_id),
                )
                row = cursor.fetchone()
                return None if row is None else self._item(row)

    def delete_for_owner(self, category_id: UUID, owner_id: UUID) -> bool:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM app_categories WHERE id = %s AND user_id = %s RETURNING id",
                    (category_id, owner_id),
                )
                return cursor.fetchone() is not None


class PostgresTagStore(_PostgresOrganizationStore):
    @staticmethod
    def _item(row: tuple[object, ...]) -> Tag:
        return Tag(UUID(str(row[0])), UUID(str(row[1])), str(row[2]), row[3], row[4])

    def list_for_owner(self, owner_id: UUID) -> list[Tag]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, user_id, name, created_at, updated_at
                    FROM app_tags
                    WHERE user_id = %s
                    ORDER BY created_at ASC, name ASC, id ASC
                    """,
                    (owner_id,),
                )
                return [self._item(row) for row in cursor.fetchall()]

    def get_for_owner(self, tag_id: UUID, owner_id: UUID) -> Tag | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, user_id, name, created_at, updated_at
                    FROM app_tags WHERE id = %s AND user_id = %s
                    """,
                    (tag_id, owner_id),
                )
                row = cursor.fetchone()
        return None if row is None else self._item(row)

    def create_for_owner(self, owner_id: UUID, name: str) -> Tag:
        normalized = _normalize_name(name)
        tag_id = uuid4()
        try:
            with self._connect() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO app_tags (id, user_id, name)
                        VALUES (%s, %s, %s)
                        RETURNING id, user_id, name, created_at, updated_at
                        """,
                        (tag_id, owner_id, normalized),
                    )
                    return self._item(cursor.fetchone())
        except Exception as exc:
            if (
                exc.__class__.__module__.startswith("psycopg")
                and exc.__class__.__name__ == "UniqueViolation"
            ):
                raise TagNameAlreadyExists() from exc
            raise

    def update_for_owner(self, tag_id: UUID, owner_id: UUID, name: str) -> Tag | None:
        normalized = _normalize_name(name)
        try:
            with self._connect() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        UPDATE app_tags
                        SET name = %s, updated_at = now()
                        WHERE id = %s AND user_id = %s
                        RETURNING id, user_id, name, created_at, updated_at
                        """,
                        (normalized, tag_id, owner_id),
                    )
                    row = cursor.fetchone()
                    return None if row is None else self._item(row)
        except Exception as exc:
            if (
                exc.__class__.__module__.startswith("psycopg")
                and exc.__class__.__name__ == "UniqueViolation"
            ):
                raise TagNameAlreadyExists() from exc
            raise

    def delete_for_owner(self, tag_id: UUID, owner_id: UUID) -> bool:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM app_tags WHERE id = %s AND user_id = %s RETURNING id",
                    (tag_id, owner_id),
                )
                return cursor.fetchone() is not None
