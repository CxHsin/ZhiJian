"""User-owned note-search sessions and messages."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from threading import RLock
from typing import Literal, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import Settings

SessionRole = Literal["user", "assistant"]


class NoteSearchSessionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="新对话", min_length=1, max_length=200)
    category_id: UUID | None = None
    tag_ids: list[UUID] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("title cannot be blank")
        return normalized

    @field_validator("tag_ids")
    @classmethod
    def require_unique_tags(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("tag_ids must not contain duplicates")
        return value


class NoteSearchQuestionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=4_000)
    image_draft_ids: list[UUID] = Field(default_factory=list, max_length=8)

    @field_validator("question")
    @classmethod
    def require_question_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question cannot be blank")
        return value.strip()


@dataclass(frozen=True)
class NoteSearchSession:
    id: UUID
    owner_id: UUID
    title: str
    category_id: UUID | None
    tag_ids: list[UUID]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class NoteSearchMessage:
    id: UUID
    session_id: UUID
    owner_id: UUID
    role: SessionRole
    content: str | None
    citations: list[dict[str, str]] = field(default_factory=list)
    retrieval: dict[str, object] | None = None
    error: dict[str, str] | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class NoteSearchSessionStore(Protocol):
    def create_for_owner(
        self, owner_id: UUID, payload: NoteSearchSessionInput
    ) -> NoteSearchSession: ...

    def rename_for_owner(
        self, session_id: UUID, owner_id: UUID, title: str
    ) -> NoteSearchSession | None: ...

    def delete_for_owner(self, session_id: UUID, owner_id: UUID) -> bool: ...

    def list_for_owner(self, owner_id: UUID) -> list[NoteSearchSession]: ...

    def get_for_owner(self, session_id: UUID, owner_id: UUID) -> NoteSearchSession | None: ...

    def list_messages_for_owner(
        self, session_id: UUID, owner_id: UUID
    ) -> list[NoteSearchMessage]: ...

    def append_message_for_owner(
        self,
        session_id: UUID,
        owner_id: UUID,
        *,
        role: SessionRole,
        content: str | None,
        citations: list[dict[str, str]] | None = None,
        retrieval: dict[str, object] | None = None,
        error: dict[str, str] | None = None,
    ) -> NoteSearchMessage | None: ...


def _sort_sessions(sessions: list[NoteSearchSession]) -> list[NoteSearchSession]:
    return sorted(
        sessions,
        key=lambda item: (-item.updated_at.timestamp(), item.title.casefold(), str(item.id)),
    )


class InMemoryNoteSearchSessionStore:
    """Deterministic session store for tests and local development."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._sessions: dict[UUID, NoteSearchSession] = {}
        self._messages: dict[UUID, list[NoteSearchMessage]] = {}
        self._last_timestamp: datetime | None = None

    def _next_timestamp(self) -> datetime:
        now = datetime.now(UTC)
        if self._last_timestamp is not None and now <= self._last_timestamp:
            now = self._last_timestamp + timedelta(microseconds=1)
        self._last_timestamp = now
        return now

    def create_for_owner(
        self, owner_id: UUID, payload: NoteSearchSessionInput
    ) -> NoteSearchSession:
        with self._lock:
            now = self._next_timestamp()
            session = NoteSearchSession(
                id=uuid4(),
                owner_id=owner_id,
                title=payload.title,
                category_id=payload.category_id,
                tag_ids=list(payload.tag_ids),
                created_at=now,
                updated_at=now,
            )
            self._sessions[session.id] = session
            self._messages[session.id] = []
            return session

    def rename_for_owner(
        self, session_id: UUID, owner_id: UUID, title: str
    ) -> NoteSearchSession | None:
        with self._lock:
            session = self.get_for_owner(session_id, owner_id)
            if session is None:
                return None
            updated = replace(session, title=title, updated_at=datetime.now(UTC))
            self._sessions[session_id] = updated
            return updated

    def delete_for_owner(self, session_id: UUID, owner_id: UUID) -> bool:
        with self._lock:
            if self.get_for_owner(session_id, owner_id) is None:
                return False
            del self._sessions[session_id]
            self._messages.pop(session_id, None)
            return True

    def list_for_owner(self, owner_id: UUID) -> list[NoteSearchSession]:
        with self._lock:
            return _sort_sessions(
                [session for session in self._sessions.values() if session.owner_id == owner_id]
            )

    def get_for_owner(self, session_id: UUID, owner_id: UUID) -> NoteSearchSession | None:
        with self._lock:
            session = self._sessions.get(session_id)
            return session if session is not None and session.owner_id == owner_id else None

    def list_messages_for_owner(self, session_id: UUID, owner_id: UUID) -> list[NoteSearchMessage]:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None or session.owner_id != owner_id:
                return []
            return list(self._messages.get(session_id, []))

    def append_message_for_owner(
        self,
        session_id: UUID,
        owner_id: UUID,
        *,
        role: SessionRole,
        content: str | None,
        citations: list[dict[str, str]] | None = None,
        retrieval: dict[str, object] | None = None,
        error: dict[str, str] | None = None,
    ) -> NoteSearchMessage | None:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None or session.owner_id != owner_id:
                return None
            now = self._next_timestamp()
            message = NoteSearchMessage(
                id=uuid4(),
                session_id=session_id,
                owner_id=owner_id,
                role=role,
                content=content,
                citations=list(citations or []),
                retrieval=dict(retrieval) if retrieval is not None else None,
                error=dict(error) if error is not None else None,
                created_at=now,
            )
            self._messages.setdefault(session_id, []).append(message)
            self._sessions[session_id] = replace(session, updated_at=now)
            return message


class PostgresNoteSearchSessionStore:
    """PostgreSQL persistence for user-owned sessions and safe message metadata."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _connect(self):
        try:
            import psycopg
        except ImportError as exc:  # pragma: no cover - production dependency boundary
            raise RuntimeError("database driver is unavailable") from exc
        return psycopg.connect(
            self._settings.database_url,
            connect_timeout=int(self._settings.db_connect_timeout_seconds),
        )

    @staticmethod
    def _session(row: tuple[object, ...]) -> NoteSearchSession:
        return NoteSearchSession(
            id=UUID(str(row[0])),
            owner_id=UUID(str(row[1])),
            title=str(row[2]),
            category_id=UUID(str(row[3])) if row[3] is not None else None,
            tag_ids=[UUID(str(value)) for value in (row[4] or [])],
            created_at=row[5],
            updated_at=row[6],
        )

    @staticmethod
    def _message(row: tuple[object, ...]) -> NoteSearchMessage:
        return NoteSearchMessage(
            id=UUID(str(row[0])),
            session_id=UUID(str(row[1])),
            owner_id=UUID(str(row[2])),
            role=str(row[3]),  # type: ignore[arg-type]
            content=str(row[4]) if row[4] is not None else None,
            citations=list(row[5] or []),
            retrieval=dict(row[6]) if row[6] is not None else None,
            error=dict(row[7]) if row[7] is not None else None,
            created_at=row[8],
        )

    @staticmethod
    def _jsonb(value: object) -> object:
        try:
            from psycopg.types.json import Jsonb
        except ImportError:  # pragma: no cover - production dependency boundary
            return value
        return Jsonb(value)

    @staticmethod
    def _session_select() -> str:
        return """
            SELECT s.id, s.user_id, s.title, s.category_id,
                   ARRAY(SELECT tag_id FROM app_note_search_session_tags st
                         WHERE st.session_id = s.id AND st.user_id = s.user_id
                         ORDER BY st.position ASC, st.tag_id ASC),
                   s.created_at, s.updated_at
            FROM app_note_search_sessions s
        """

    def create_for_owner(
        self, owner_id: UUID, payload: NoteSearchSessionInput
    ) -> NoteSearchSession:
        session_id = uuid4()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO app_note_search_sessions (id, user_id, title, category_id)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (session_id, owner_id, payload.title, payload.category_id),
                )
                if payload.tag_ids:
                    cursor.executemany(
                        """
                        INSERT INTO app_note_search_session_tags
                            (session_id, user_id, tag_id, position)
                        VALUES (%s, %s, %s, %s)
                        """,
                        [
                            (session_id, owner_id, tag_id, position)
                            for position, tag_id in enumerate(payload.tag_ids)
                        ],
                    )
                cursor.execute(
                    self._session_select() + "WHERE s.id = %s AND s.user_id = %s",
                    (session_id, owner_id),
                )
                return self._session(cursor.fetchone())

    def rename_for_owner(
        self, session_id: UUID, owner_id: UUID, title: str
    ) -> NoteSearchSession | None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE app_note_search_sessions SET title = %s, updated_at = now() "
                "WHERE id = %s AND user_id = %s",
                (title, session_id, owner_id),
            )
        return self.get_for_owner(session_id, owner_id)

    def delete_for_owner(self, session_id: UUID, owner_id: UUID) -> bool:
        with self._connect() as connection:
            result = connection.execute(
                "DELETE FROM app_note_search_sessions WHERE id = %s AND user_id = %s",
                (session_id, owner_id),
            )
            return result.rowcount > 0

    def list_for_owner(self, owner_id: UUID) -> list[NoteSearchSession]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    self._session_select()
                    + "WHERE s.user_id = %s ORDER BY s.updated_at DESC, s.title ASC, s.id ASC",
                    (owner_id,),
                )
                return [self._session(row) for row in cursor.fetchall()]

    def get_for_owner(self, session_id: UUID, owner_id: UUID) -> NoteSearchSession | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    self._session_select() + "WHERE s.id = %s AND s.user_id = %s",
                    (session_id, owner_id),
                )
                row = cursor.fetchone()
        return None if row is None else self._session(row)

    def list_messages_for_owner(self, session_id: UUID, owner_id: UUID) -> list[NoteSearchMessage]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, session_id, user_id, role, content, citations,
                           retrieval, error, created_at
                    FROM app_note_search_messages
                    WHERE session_id = %s AND user_id = %s
                    ORDER BY created_at ASC, id ASC
                    """,
                    (session_id, owner_id),
                )
                return [self._message(row) for row in cursor.fetchall()]

    def append_message_for_owner(
        self,
        session_id: UUID,
        owner_id: UUID,
        *,
        role: SessionRole,
        content: str | None,
        citations: list[dict[str, str]] | None = None,
        retrieval: dict[str, object] | None = None,
        error: dict[str, str] | None = None,
    ) -> NoteSearchMessage | None:
        message_id = uuid4()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO app_note_search_messages
                        (id, session_id, user_id, role, content, citations, retrieval, error)
                    SELECT %s, s.id, s.user_id, %s, %s, %s, %s, %s
                    FROM app_note_search_sessions s
                    WHERE s.id = %s AND s.user_id = %s
                    RETURNING id, session_id, user_id, role, content, citations,
                              retrieval, error, created_at
                    """,
                    (
                        message_id,
                        role,
                        content,
                        self._jsonb(citations or []),
                        self._jsonb(retrieval) if retrieval is not None else None,
                        self._jsonb(error) if error is not None else None,
                        session_id,
                        owner_id,
                    ),
                )
                row = cursor.fetchone()
                if row is None:
                    return None
                cursor.execute(
                    "UPDATE app_note_search_sessions SET updated_at = now() "
                    "WHERE id = %s AND user_id = %s",
                    (session_id, owner_id),
                )
                return self._message(row)
