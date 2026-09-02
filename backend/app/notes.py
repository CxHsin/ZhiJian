"""Formal note persistence and validation."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from threading import RLock
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import Settings
from .errors import PublicApiError
from .organization import Category, Tag


class NoteNotFound(PublicApiError):
    def __init__(self) -> None:
        super().__init__(404, "NOTE_NOT_FOUND", "the requested note was not found")


class NoteInput(BaseModel):
    """The complete user-confirmed content needed for a formal note."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=100_000)
    category_id: UUID | None = None
    tag_ids: list[UUID] = Field(default_factory=list)
    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("title cannot be blank")
        return normalized

    @field_validator("body")
    @classmethod
    def require_body_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("body cannot be blank")
        return value

    @field_validator("tag_ids")
    @classmethod
    def require_unique_tags(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("tag_ids must not contain duplicates")
        return value


class StoredNoteInput(NoteInput):
    """Internal note payload carrying server-owned image and OCR metadata."""

    source_image_id: UUID | None = None
    source_image_storage_key: str | None = None
    source_image_filename: str | None = Field(default=None, max_length=255)
    source_image_content_type: str | None = Field(default=None, max_length=100)
    source_image_size: int | None = Field(default=None, ge=1)
    source_image_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    latest_ocr_text: str | None = Field(default=None, max_length=100_000)
    latest_ocr_blocks: list[dict[str, object]] | None = None


@dataclass(frozen=True)
class FormalNote:
    id: UUID
    owner_id: UUID
    title: str
    body: str
    created_at: datetime
    updated_at: datetime
    source_image_id: UUID | None = None
    source_image_storage_key: str | None = None
    source_image_filename: str | None = None
    source_image_content_type: str | None = None
    source_image_size: int | None = None
    source_image_sha256: str | None = None
    latest_ocr_text: str | None = None
    latest_ocr_blocks: list[dict[str, object]] | None = None
    category_id: UUID | None = None
    tag_ids: list[UUID] = field(default_factory=list)
    content_version: int = 1


class NoteStore(Protocol):
    def create_for_owner(
        self,
        owner_id: UUID,
        payload: NoteInput,
        *,
        category: Category | None = None,
        tags: list[Tag] | None = None,
    ) -> FormalNote: ...

    def list_for_owner(self, owner_id: UUID) -> list[FormalNote]: ...

    def get_for_owner(self, note_id: UUID, owner_id: UUID) -> FormalNote | None: ...

    def update_for_owner(
        self,
        note_id: UUID,
        owner_id: UUID,
        payload: NoteInput,
        *,
        category: Category | None = None,
        tags: list[Tag] | None = None,
        organization_provided: bool = False,
    ) -> FormalNote | None: ...

    def delete_for_owner(self, note_id: UUID, owner_id: UUID) -> bool: ...

    def clear_category_for_owner(self, category_id: UUID, owner_id: UUID) -> None: ...

    def remove_tag_for_owner(self, tag_id: UUID, owner_id: UUID) -> None: ...


def _sort_notes(notes: list[FormalNote]) -> list[FormalNote]:
    """Sort normal browsing results by recency, then title, then id."""

    return sorted(
        notes,
        key=lambda note: (-note.updated_at.timestamp(), note.title.casefold(), str(note.id)),
    )


class InMemoryNoteStore:
    """Deterministic note store used by the test environment."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._notes: dict[UUID, FormalNote] = {}
        self._last_timestamp: datetime | None = None

    def _next_timestamp(self) -> datetime:
        now = datetime.now(UTC)
        if self._last_timestamp is not None and now <= self._last_timestamp:
            now = self._last_timestamp + timedelta(microseconds=1)
        self._last_timestamp = now
        return now

    def create_for_owner(
        self,
        owner_id: UUID,
        payload: NoteInput,
        *,
        category: Category | None = None,
        tags: list[Tag] | None = None,
    ) -> FormalNote:
        with self._lock:
            now = self._next_timestamp()
            note = FormalNote(
                uuid4(),
                owner_id,
                payload.title,
                payload.body,
                now,
                now,
                _optional_payload_value(payload, "source_image_id"),
                _optional_payload_value(payload, "source_image_storage_key"),
                _optional_payload_value(payload, "source_image_filename"),
                _optional_payload_value(payload, "source_image_content_type"),
                _optional_payload_value(payload, "source_image_size"),
                _optional_payload_value(payload, "source_image_sha256"),
                _optional_payload_value(payload, "latest_ocr_text"),
                _optional_payload_value(payload, "latest_ocr_blocks"),
                category_id=category.id if category is not None else None,
                tag_ids=[tag.id for tag in tags or []],
            )
            self._notes[note.id] = note
        return note

    def list_for_owner(self, owner_id: UUID) -> list[FormalNote]:
        with self._lock:
            notes = [note for note in self._notes.values() if note.owner_id == owner_id]
        return _sort_notes(notes)

    def get_for_owner(self, note_id: UUID, owner_id: UUID) -> FormalNote | None:
        with self._lock:
            note = self._notes.get(note_id)
            if note is None or note.owner_id != owner_id:
                return None
            return note

    def update_for_owner(
        self,
        note_id: UUID,
        owner_id: UUID,
        payload: NoteInput,
        *,
        category: Category | None = None,
        tags: list[Tag] | None = None,
        organization_provided: bool = False,
    ) -> FormalNote | None:
        with self._lock:
            current = self._notes.get(note_id)
            if current is None or current.owner_id != owner_id:
                return None
            updated = FormalNote(
                id=current.id,
                owner_id=current.owner_id,
                title=payload.title,
                body=payload.body,
                created_at=current.created_at,
                updated_at=self._next_timestamp(),
                source_image_id=(
                    _optional_payload_value(payload, "source_image_id")
                    if _optional_payload_value(payload, "source_image_id") is not None
                    else current.source_image_id
                ),
                source_image_storage_key=(
                    _optional_payload_value(payload, "source_image_storage_key")
                    if _optional_payload_value(payload, "source_image_storage_key") is not None
                    else current.source_image_storage_key
                ),
                source_image_filename=(
                    _optional_payload_value(payload, "source_image_filename")
                    if _optional_payload_value(payload, "source_image_filename") is not None
                    else current.source_image_filename
                ),
                source_image_content_type=(
                    _optional_payload_value(payload, "source_image_content_type")
                    if _optional_payload_value(payload, "source_image_content_type") is not None
                    else current.source_image_content_type
                ),
                source_image_size=(
                    _optional_payload_value(payload, "source_image_size")
                    if _optional_payload_value(payload, "source_image_size") is not None
                    else current.source_image_size
                ),
                source_image_sha256=(
                    _optional_payload_value(payload, "source_image_sha256")
                    if _optional_payload_value(payload, "source_image_sha256") is not None
                    else current.source_image_sha256
                ),
                latest_ocr_text=(
                    _optional_payload_value(payload, "latest_ocr_text")
                    if _optional_payload_value(payload, "latest_ocr_text") is not None
                    else current.latest_ocr_text
                ),
                latest_ocr_blocks=(
                    _optional_payload_value(payload, "latest_ocr_blocks")
                    if _optional_payload_value(payload, "latest_ocr_blocks") is not None
                    else current.latest_ocr_blocks
                ),
                category_id=(
                    category.id if category is not None else None
                ) if organization_provided else current.category_id,
                tag_ids=(
                    [tag.id for tag in tags or []]
                    if organization_provided
                    else current.tag_ids
                ),
                content_version=current.content_version + 1,
            )
            self._notes[note_id] = updated
            return updated

    def delete_for_owner(self, note_id: UUID, owner_id: UUID) -> bool:
        with self._lock:
            current = self._notes.get(note_id)
            if current is None or current.owner_id != owner_id:
                return False
            del self._notes[note_id]
            return True

    def clear_category_for_owner(self, category_id: UUID, owner_id: UUID) -> None:
        with self._lock:
            for note_id, current in self._notes.items():
                if current.owner_id == owner_id and current.category_id == category_id:
                    self._notes[note_id] = replace(
                        current, category_id=None, updated_at=self._next_timestamp()
                    )

    def remove_tag_for_owner(self, tag_id: UUID, owner_id: UUID) -> None:
        with self._lock:
            for note_id, current in self._notes.items():
                if current.owner_id == owner_id and tag_id in current.tag_ids:
                    self._notes[note_id] = replace(
                        current,
                        tag_ids=[item for item in current.tag_ids if item != tag_id],
                        updated_at=self._next_timestamp(),
                    )


class PostgresNoteStore:
    """PostgreSQL-backed formal note store with owner-scoped queries."""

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

    @staticmethod
    def _note(row: tuple[object, ...]) -> FormalNote:
        return FormalNote(
            id=UUID(str(row[0])),
            owner_id=UUID(str(row[1])),
            title=str(row[2]),
            body=str(row[3]),
            created_at=row[4],
            updated_at=row[5],
            source_image_id=UUID(str(row[7])) if row[7] is not None else None,
            source_image_storage_key=str(row[8]) if row[8] is not None else None,
            source_image_filename=str(row[9]) if row[9] is not None else None,
            source_image_content_type=str(row[10]) if row[10] is not None else None,
            source_image_size=int(row[11]) if row[11] is not None else None,
            source_image_sha256=str(row[12]) if row[12] is not None else None,
            latest_ocr_text=str(row[13]) if row[13] is not None else None,
            latest_ocr_blocks=row[14],
            category_id=UUID(str(row[15])) if row[15] is not None else None,
            tag_ids=[UUID(str(value)) for value in (row[16] or [])],
            content_version=int(row[6]),
        )

    @staticmethod
    def _select() -> str:
        return """
            SELECT id, user_id, title, body, created_at, updated_at, content_version,
                   source_image_id, source_image_storage_key, source_image_filename,
                   source_image_content_type, source_image_size, source_image_sha256,
                   latest_ocr_text, latest_ocr_blocks, category_id,
                   ARRAY(SELECT tag_id FROM app_note_tags nt
                         WHERE nt.note_id = app_formal_notes.id
                         ORDER BY nt.position ASC, nt.tag_id ASC)
            FROM app_formal_notes
        """

    def create_for_owner(
        self,
        owner_id: UUID,
        payload: NoteInput,
        *,
        category: Category | None = None,
        tags: list[Tag] | None = None,
    ) -> FormalNote:
        note_id = uuid4()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO app_formal_notes
                        (id, user_id, title, body, source_image_id, source_image_storage_key,
                         source_image_filename, source_image_content_type, source_image_size,
                         source_image_sha256, latest_ocr_text, latest_ocr_blocks, category_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id, user_id, title, body, created_at, updated_at, content_version,
                              source_image_id, source_image_storage_key, source_image_filename,
                              source_image_content_type, source_image_size, source_image_sha256,
                              latest_ocr_text, latest_ocr_blocks, category_id,
                              ARRAY(
                                  SELECT tag_id FROM app_note_tags nt
                                  WHERE nt.note_id = app_formal_notes.id
                                  ORDER BY nt.position ASC, nt.tag_id ASC
                              )
                    """,
                    (
                        note_id,
                        owner_id,
                        payload.title,
                        payload.body,
                        _optional_payload_value(payload, "source_image_id"),
                        _optional_payload_value(payload, "source_image_storage_key"),
                        _optional_payload_value(payload, "source_image_filename"),
                        _optional_payload_value(payload, "source_image_content_type"),
                        _optional_payload_value(payload, "source_image_size"),
                        _optional_payload_value(payload, "source_image_sha256"),
                        _optional_payload_value(payload, "latest_ocr_text"),
                        _jsonb(_optional_payload_value(payload, "latest_ocr_blocks")),
                        category.id if category is not None else None,
                    ),
                )
                cursor.fetchone()
                self._replace_tags(cursor, note_id, owner_id, tags or [])
                cursor.execute(
                    self._select() + " WHERE id = %s AND user_id = %s",
                    (note_id, owner_id),
                )
                return self._note(cursor.fetchone())

    def list_for_owner(self, owner_id: UUID) -> list[FormalNote]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    self._select()
                    + """
                    WHERE user_id = %s
                    ORDER BY updated_at DESC, title ASC, id ASC
                    """,
                    (owner_id,),
                )
                return [self._note(row) for row in cursor.fetchall()]

    def get_for_owner(self, note_id: UUID, owner_id: UUID) -> FormalNote | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    self._select() + "WHERE id = %s AND user_id = %s",
                    (note_id, owner_id),
                )
                row = cursor.fetchone()
        return None if row is None else self._note(row)

    def update_for_owner(
        self,
        note_id: UUID,
        owner_id: UUID,
        payload: NoteInput,
        *,
        category: Category | None = None,
        tags: list[Tag] | None = None,
        organization_provided: bool = False,
    ) -> FormalNote | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE app_formal_notes
                    SET title = %s, body = %s,
                        content_version = content_version + 1,
                        source_image_id = COALESCE(%s, source_image_id),
                        source_image_storage_key = COALESCE(%s, source_image_storage_key),
                        source_image_filename = COALESCE(%s, source_image_filename),
                        source_image_content_type = COALESCE(%s, source_image_content_type),
                        source_image_size = COALESCE(%s, source_image_size),
                        source_image_sha256 = COALESCE(%s, source_image_sha256),
                        latest_ocr_text = COALESCE(%s, latest_ocr_text),
                        latest_ocr_blocks = COALESCE(%s, latest_ocr_blocks),
                        category_id = CASE WHEN %s THEN %s ELSE category_id END,
                        updated_at = now()
                    WHERE id = %s AND user_id = %s
                    RETURNING id, user_id, title, body, created_at, updated_at, content_version,
                              source_image_id, source_image_storage_key, source_image_filename,
                              source_image_content_type, source_image_size, source_image_sha256,
                              latest_ocr_text, latest_ocr_blocks, category_id,
                              ARRAY(
                                  SELECT tag_id FROM app_note_tags nt
                                  WHERE nt.note_id = app_formal_notes.id
                                  ORDER BY nt.position ASC, nt.tag_id ASC
                              )
                    """,
                    (
                        payload.title,
                        payload.body,
                        _optional_payload_value(payload, "source_image_id"),
                        _optional_payload_value(payload, "source_image_storage_key"),
                        _optional_payload_value(payload, "source_image_filename"),
                        _optional_payload_value(payload, "source_image_content_type"),
                        _optional_payload_value(payload, "source_image_size"),
                        _optional_payload_value(payload, "source_image_sha256"),
                        _optional_payload_value(payload, "latest_ocr_text"),
                        _jsonb(_optional_payload_value(payload, "latest_ocr_blocks")),
                        organization_provided,
                        category.id if category is not None else None,
                        note_id,
                        owner_id,
                    ),
                )
                row = cursor.fetchone()
                if row is not None and organization_provided:
                    self._replace_tags(cursor, note_id, owner_id, tags or [])
                    cursor.execute(
                        self._select() + " WHERE id = %s AND user_id = %s",
                        (note_id, owner_id),
                    )
                    row = cursor.fetchone()
        return None if row is None else self._note(row)

    def delete_for_owner(self, note_id: UUID, owner_id: UUID) -> bool:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    DELETE FROM app_formal_notes
                    WHERE id = %s AND user_id = %s
                    RETURNING id
                    """,
                    (note_id, owner_id),
                )
                return cursor.fetchone() is not None

    @staticmethod
    def _replace_tags(cursor, note_id: UUID, owner_id: UUID, tags: list[Tag]) -> None:
        cursor.execute(
            "DELETE FROM app_note_tags WHERE note_id = %s AND user_id = %s",
            (note_id, owner_id),
        )
        if tags:
            cursor.executemany(
                "INSERT INTO app_note_tags (note_id, user_id, tag_id, position) "
                "VALUES (%s, %s, %s, %s)",
                [
                    (note_id, owner_id, tag.id, position)
                    for position, tag in enumerate(tags)
                ],
            )

    def clear_category_for_owner(self, category_id: UUID, owner_id: UUID) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE app_formal_notes SET category_id = NULL, updated_at = now() "
                    "WHERE category_id = %s AND user_id = %s",
                    (category_id, owner_id),
                )

    def remove_tag_for_owner(self, tag_id: UUID, owner_id: UUID) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM app_note_tags WHERE tag_id = %s AND user_id = %s",
                    (tag_id, owner_id),
                )


def _jsonb(value: object) -> object:
    """Adapt optional JSON values without making psycopg a test dependency."""

    if value is None:
        return None
    try:
        from psycopg.types.json import Jsonb
    except ImportError:  # pragma: no cover - production dependency boundary
        return value
    return Jsonb(value)


def _optional_payload_value(payload: NoteInput, name: str) -> object | None:
    """Read server-owned metadata only when an internal payload carries it."""

    return getattr(payload, name, None)
