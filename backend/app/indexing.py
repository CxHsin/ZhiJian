"""Asynchronous semantic-index state, queueing, and Worker processing."""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from threading import RLock
from time import perf_counter
from typing import Literal, Protocol
from uuid import UUID, uuid4

from .ai import AIAdapter, AIResult, safe_failure
from .config import Settings
from .errors import PublicApiError
from .notes import FormalNote, NoteStore
from .observability import RuntimeMetricsSink, elapsed_milliseconds

IndexStatus = Literal["pending", "ready", "failed", "invalid", "unavailable"]
JobStatus = Literal["pending", "processing", "completed", "failed", "superseded"]
logger = logging.getLogger(__name__)


class SemanticIndexRetryNotAllowed(PublicApiError):
    def __init__(self) -> None:
        super().__init__(
            409,
            "SEMANTIC_INDEX_NOT_RETRYABLE",
            "the semantic index is not ready for retry",
        )


@dataclass(frozen=True)
class SemanticIndex:
    note_id: UUID
    owner_id: UUID
    content_version: int
    status: IndexStatus
    indexed_content_version: int | None = None
    embedding_model: str | None = None
    embedding_dimension: int | None = None
    chunk_count: int = 0
    failure_category: str | None = None
    recovery_direction: str | None = None
    updated_at: datetime | None = None
    active_job_id: UUID | None = None


@dataclass(frozen=True)
class SemanticIndexJob:
    id: UUID
    note_id: UUID
    owner_id: UUID
    content_version: int
    title: str
    body: str
    status: JobStatus
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class SemanticChunk:
    note_id: UUID
    owner_id: UUID
    content_version: int
    chunk_index: int
    title: str
    text: str
    source_start: int
    source_end: int
    embedding: tuple[float, ...]


class SemanticIndexStore(Protocol):
    def enqueue(self, note: FormalNote) -> SemanticIndex: ...

    def get_for_owner(self, note_id: UUID, owner_id: UUID) -> SemanticIndex | None: ...

    def get_ready_chunks_for_owner(self, owner_id: UUID) -> list[SemanticChunk]: ...

    def delete_for_owner(self, note_id: UUID, owner_id: UUID) -> None: ...

    def invalidate_for_owner(self, owner_id: UUID) -> None: ...

    def claim_next(self, owner_id: UUID | None = None) -> SemanticIndexJob | None: ...

    def discard(self, job: SemanticIndexJob) -> None: ...

    def mark_ready(
        self,
        job: SemanticIndexJob,
        chunks: list[SemanticChunk],
        *,
        model: str | None,
        dimension: int,
    ) -> bool: ...

    def mark_failed(
        self,
        job: SemanticIndexJob,
        *,
        status: Literal["failed", "unavailable"],
        category: str,
        recovery_direction: str,
    ) -> bool: ...

    def queue_summary(self) -> dict[str, int]: ...


def _now() -> datetime:
    return datetime.now(UTC)


def _split_body_into_chunks(body: str, *, max_chars: int = 2000) -> list[tuple[int, int, str]]:
    """Split confirmed text while retaining stable character offsets."""

    return [
        (start, min(start + max_chars, len(body)), body[start : start + max_chars])
        for start in range(0, len(body), max_chars)
    ]


class InMemorySemanticIndexStore:
    """Deterministic queue and index store used by API contract tests."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._indexes: dict[tuple[UUID, UUID], SemanticIndex] = {}
        self._jobs: dict[UUID, SemanticIndexJob] = {}
        self._chunks: dict[tuple[UUID, UUID], list[SemanticChunk]] = {}

    def enqueue(self, note: FormalNote) -> SemanticIndex:
        now = _now()
        job = SemanticIndexJob(
            id=uuid4(),
            note_id=note.id,
            owner_id=note.owner_id,
            content_version=note.content_version,
            title=note.title,
            body=note.body,
            status="pending",
            created_at=now,
            updated_at=now,
        )
        key = (note.owner_id, note.id)
        with self._lock:
            current = self._indexes.get(key)
            if current is not None and current.content_version > note.content_version:
                return current
            for job_id, existing in self._jobs.items():
                if (
                    existing.note_id == note.id
                    and existing.owner_id == note.owner_id
                    and existing.status in {"pending", "processing"}
                ):
                    self._jobs[job_id] = replace(existing, status="superseded", updated_at=now)
            self._chunks.pop(key, None)
            index = SemanticIndex(
                note_id=note.id,
                owner_id=note.owner_id,
                content_version=note.content_version,
                status="pending",
                updated_at=now,
                active_job_id=job.id,
            )
            self._indexes[key] = index
            self._jobs[job.id] = job
            return index

    def get_for_owner(self, note_id: UUID, owner_id: UUID) -> SemanticIndex | None:
        with self._lock:
            return self._indexes.get((owner_id, note_id))

    def get_ready_chunks_for_owner(self, owner_id: UUID) -> list[SemanticChunk]:
        with self._lock:
            ready: list[SemanticChunk] = []
            for (index_owner_id, _), index in self._indexes.items():
                if (
                    index_owner_id != owner_id
                    or index.status != "ready"
                    or index.indexed_content_version != index.content_version
                ):
                    continue
                ready.extend(
                    chunk
                    for chunk in self._chunks.get((owner_id, index.note_id), [])
                    if chunk.owner_id == owner_id
                    and chunk.content_version == index.content_version
                )
            return sorted(ready, key=lambda chunk: (str(chunk.note_id), chunk.chunk_index))

    def delete_for_owner(self, note_id: UUID, owner_id: UUID) -> None:
        key = (owner_id, note_id)
        with self._lock:
            self._indexes.pop(key, None)
            self._chunks.pop(key, None)
            for job_id, job in list(self._jobs.items()):
                if job.note_id == note_id and job.owner_id == owner_id:
                    del self._jobs[job_id]

    def invalidate_for_owner(self, owner_id: UUID) -> None:
        now = _now()
        with self._lock:
            for job_id, job in self._jobs.items():
                if job.owner_id == owner_id and job.status in {"pending", "processing"}:
                    self._jobs[job_id] = replace(job, status="superseded", updated_at=now)
            for key, index in list(self._indexes.items()):
                if key[0] != owner_id:
                    continue
                self._chunks.pop(key, None)
                self._indexes[key] = replace(
                    index,
                    status="invalid",
                    indexed_content_version=None,
                    embedding_model=None,
                    embedding_dimension=None,
                    chunk_count=0,
                    failure_category=None,
                    recovery_direction=None,
                    updated_at=now,
                    active_job_id=None,
                )

    def claim_next(self, owner_id: UUID | None = None) -> SemanticIndexJob | None:
        with self._lock:
            candidates = [
                job
                for job in self._jobs.values()
                if job.status == "pending" and (owner_id is None or job.owner_id == owner_id)
            ]
            if not candidates:
                return None
            job = min(candidates, key=lambda item: (item.created_at, str(item.id)))
            claimed = replace(job, status="processing", updated_at=_now())
            self._jobs[job.id] = claimed
            return claimed

    def discard(self, job: SemanticIndexJob) -> None:
        with self._lock:
            current = self._jobs.get(job.id)
            if current is not None:
                self._jobs[job.id] = replace(current, status="superseded", updated_at=_now())

    def mark_ready(
        self,
        job: SemanticIndexJob,
        chunks: list[SemanticChunk],
        *,
        model: str | None,
        dimension: int,
    ) -> bool:
        key = (job.owner_id, job.note_id)
        with self._lock:
            current = self._indexes.get(key)
            if (
                current is None
                or current.active_job_id != job.id
                or current.content_version != job.content_version
            ):
                self.discard(job)
                return False
            now = _now()
            self._chunks[key] = list(chunks)
            self._indexes[key] = replace(
                current,
                status="ready",
                indexed_content_version=job.content_version,
                embedding_model=model,
                embedding_dimension=dimension,
                chunk_count=len(chunks),
                failure_category=None,
                recovery_direction=None,
                updated_at=now,
            )
            self._jobs[job.id] = replace(job, status="completed", updated_at=now)
            return True

    def mark_failed(
        self,
        job: SemanticIndexJob,
        *,
        status: Literal["failed", "unavailable"],
        category: str,
        recovery_direction: str,
    ) -> bool:
        key = (job.owner_id, job.note_id)
        with self._lock:
            current = self._indexes.get(key)
            if (
                current is None
                or current.active_job_id != job.id
                or current.content_version != job.content_version
            ):
                self.discard(job)
                return False
            now = _now()
            self._chunks.pop(key, None)
            self._indexes[key] = replace(
                current,
                status=status,
                indexed_content_version=None,
                embedding_model=None,
                embedding_dimension=None,
                chunk_count=0,
                failure_category=category,
                recovery_direction=recovery_direction,
                updated_at=now,
            )
            self._jobs[job.id] = replace(job, status="failed", updated_at=now)
            return True

    def queue_summary(self) -> dict[str, int]:
        with self._lock:
            counts = {
                status: 0
                for status in ("pending", "processing", "completed", "failed", "superseded")
            }
            for job in self._jobs.values():
                counts[job.status] += 1
            return counts


class PostgresSemanticIndexStore:
    """PostgreSQL/pgvector-backed semantic index and durable job queue."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _connect(self):
        try:
            import psycopg
        except ImportError as exc:  # pragma: no cover - production install boundary
            raise RuntimeError("database driver is unavailable") from exc
        return psycopg.connect(
            self._settings.database_url,
            connect_timeout=int(self._settings.db_connect_timeout_seconds),
        )

    @staticmethod
    def _row_to_semantic_index(row: tuple[object, ...]) -> SemanticIndex:
        return SemanticIndex(
            note_id=UUID(str(row[0])),
            owner_id=UUID(str(row[1])),
            content_version=int(row[2]),
            status=str(row[3]),  # type: ignore[arg-type]
            indexed_content_version=(int(row[4]) if row[4] is not None else None),
            embedding_model=str(row[5]) if row[5] is not None else None,
            embedding_dimension=int(row[6]) if row[6] is not None else None,
            chunk_count=int(row[7]),
            failure_category=str(row[8]) if row[8] is not None else None,
            recovery_direction=str(row[9]) if row[9] is not None else None,
            updated_at=row[10],
            active_job_id=UUID(str(row[11])) if row[11] is not None else None,
        )

    @staticmethod
    def _row_to_semantic_index_job(row: tuple[object, ...]) -> SemanticIndexJob:
        return SemanticIndexJob(
            id=UUID(str(row[0])),
            note_id=UUID(str(row[1])),
            owner_id=UUID(str(row[2])),
            content_version=int(row[3]),
            title=str(row[4]),
            body=str(row[5]),
            status=str(row[6]),  # type: ignore[arg-type]
            created_at=row[7],
            updated_at=row[8],
        )

    @staticmethod
    def _index_select() -> str:
        return """
            SELECT i.note_id, i.user_id, i.content_version, i.status,
                   i.indexed_content_version, i.embedding_model,
                   i.embedding_dimension, COUNT(c.id), i.failure_category,
                   i.recovery_direction, i.updated_at, i.active_job_id
            FROM app_semantic_indexes i
            LEFT JOIN app_semantic_chunks c
              ON c.note_id = i.note_id AND c.user_id = i.user_id
        """

    def enqueue(self, note: FormalNote) -> SemanticIndex:
        job_id = uuid4()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT content_version
                    FROM app_semantic_indexes
                    WHERE note_id = %s AND user_id = %s
                    FOR UPDATE
                    """,
                    (note.id, note.owner_id),
                )
                existing = cursor.fetchone()
                if existing is not None and int(existing[0]) > note.content_version:
                    cursor.execute(
                        self._index_select()
                        + """
                        WHERE i.note_id = %s AND i.user_id = %s
                        GROUP BY i.note_id, i.user_id, i.content_version, i.status,
                                 i.indexed_content_version, i.embedding_model,
                                 i.embedding_dimension, i.failure_category,
                                 i.recovery_direction, i.updated_at, i.active_job_id
                        """,
                        (note.id, note.owner_id),
                    )
                    return self._row_to_semantic_index(cursor.fetchone())
                cursor.execute(
                    """
                    UPDATE app_semantic_index_jobs
                    SET status = 'superseded', updated_at = now()
                    WHERE note_id = %s AND user_id = %s
                      AND status IN ('pending', 'processing')
                    """,
                    (note.id, note.owner_id),
                )
                cursor.execute(
                    "DELETE FROM app_semantic_chunks WHERE note_id = %s AND user_id = %s",
                    (note.id, note.owner_id),
                )
                cursor.execute(
                    """
                    INSERT INTO app_semantic_indexes
                        (note_id, user_id, content_version, status, active_job_id)
                    VALUES (%s, %s, %s, 'pending', %s)
                    ON CONFLICT (note_id) DO UPDATE SET
                        user_id = EXCLUDED.user_id,
                        content_version = EXCLUDED.content_version,
                        status = 'pending', indexed_content_version = NULL,
                        embedding_model = NULL, embedding_dimension = NULL,
                        failure_category = NULL, recovery_direction = NULL,
                        active_job_id = EXCLUDED.active_job_id, updated_at = now()
                    """,
                    (note.id, note.owner_id, note.content_version, job_id),
                )
                cursor.execute(
                    """
                    INSERT INTO app_semantic_index_jobs
                        (id, note_id, user_id, content_version, title, body, status)
                    VALUES (%s, %s, %s, %s, %s, %s, 'pending')
                    """,
                    (job_id, note.id, note.owner_id, note.content_version, note.title, note.body),
                )
                cursor.execute(
                    self._index_select()
                    + """
                    WHERE i.note_id = %s AND i.user_id = %s
                    GROUP BY i.note_id, i.user_id, i.content_version, i.status,
                             i.indexed_content_version, i.embedding_model,
                             i.embedding_dimension, i.failure_category,
                             i.recovery_direction, i.updated_at, i.active_job_id
                    """,
                    (note.id, note.owner_id),
                )
                return self._row_to_semantic_index(cursor.fetchone())

    def get_for_owner(self, note_id: UUID, owner_id: UUID) -> SemanticIndex | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    self._index_select()
                    + """
                    WHERE i.note_id = %s AND i.user_id = %s
                    GROUP BY i.note_id, i.user_id, i.content_version, i.status,
                             i.indexed_content_version, i.embedding_model,
                             i.embedding_dimension, i.failure_category,
                             i.recovery_direction, i.updated_at, i.active_job_id
                    """,
                    (note_id, owner_id),
                )
                row = cursor.fetchone()
        return None if row is None else self._row_to_semantic_index(row)

    @staticmethod
    def _row_to_semantic_chunk(row: tuple[object, ...]) -> SemanticChunk:
        raw_embedding = row[8]
        if isinstance(raw_embedding, str):
            value = raw_embedding.strip()
            values = value[1:-1].split(",") if value.startswith("[") and value.endswith("]") else []
        elif isinstance(raw_embedding, Sequence) and not isinstance(
            raw_embedding, (bytes, bytearray)
        ):
            values = list(raw_embedding)
        else:
            values = []
        try:
            embedding = tuple(float(value) for value in values)
        except (TypeError, ValueError, OverflowError):
            embedding = ()
        return SemanticChunk(
            note_id=UUID(str(row[0])),
            owner_id=UUID(str(row[1])),
            content_version=int(row[2]),
            chunk_index=int(row[3]),
            title=str(row[4]),
            text=str(row[5]),
            source_start=int(row[6]),
            source_end=int(row[7]),
            embedding=embedding,
        )

    def get_ready_chunks_for_owner(self, owner_id: UUID) -> list[SemanticChunk]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT c.note_id, c.user_id, c.content_version, c.chunk_index,
                           c.title, c.text, c.source_start, c.source_end, c.embedding::text
                    FROM app_semantic_chunks c
                    JOIN app_semantic_indexes i
                      ON i.note_id = c.note_id AND i.user_id = c.user_id
                    WHERE c.user_id = %s
                      AND i.status = 'ready'
                      AND i.indexed_content_version = i.content_version
                      AND c.content_version = i.content_version
                    ORDER BY c.note_id ASC, c.chunk_index ASC
                    """,
                    (owner_id,),
                )
                rows = cursor.fetchall()
        return [self._row_to_semantic_chunk(row) for row in rows]

    def queue_summary(self) -> dict[str, int]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT status, COUNT(*) FROM app_semantic_index_jobs GROUP BY status"
                )
                rows = cursor.fetchall()
        counts = {
            status: 0
            for status in ("pending", "processing", "completed", "failed", "superseded")
        }
        for status, count in rows:
            if str(status) in counts:
                counts[str(status)] = int(count)
        return counts

    def delete_for_owner(self, note_id: UUID, owner_id: UUID) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM app_semantic_indexes WHERE note_id = %s AND user_id = %s",
                    (note_id, owner_id),
                )

    def invalidate_for_owner(self, owner_id: UUID) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE app_semantic_index_jobs
                    SET status = 'superseded', updated_at = now()
                    WHERE user_id = %s AND status IN ('pending', 'processing')
                    """,
                    (owner_id,),
                )
                cursor.execute(
                    """
                    DELETE FROM app_semantic_chunks WHERE user_id = %s
                    """,
                    (owner_id,),
                )
                cursor.execute(
                    """
                    UPDATE app_semantic_indexes
                    SET status = 'invalid', indexed_content_version = NULL,
                        embedding_model = NULL, embedding_dimension = NULL,
                        failure_category = NULL, recovery_direction = NULL,
                        active_job_id = NULL, updated_at = now()
                    WHERE user_id = %s
                    """,
                    (owner_id,),
                )

    def claim_next(self, owner_id: UUID | None = None) -> SemanticIndexJob | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                query = """
                    SELECT id, note_id, user_id, content_version, title, body,
                           status, created_at, updated_at
                    FROM app_semantic_index_jobs
                    WHERE status = 'pending'
                """
                params: list[object] = []
                if owner_id is not None:
                    query += " AND user_id = %s"
                    params.append(owner_id)
                query += " ORDER BY created_at ASC, id ASC FOR UPDATE SKIP LOCKED LIMIT 1"
                cursor.execute(query, params)
                row = cursor.fetchone()
                if row is None:
                    return None
                cursor.execute(
                    """
                    UPDATE app_semantic_index_jobs
                    SET status = 'processing', updated_at = now()
                    WHERE id = %s
                    RETURNING id, note_id, user_id, content_version, title, body,
                              status, created_at, updated_at
                    """,
                    (row[0],),
                )
                return self._row_to_semantic_index_job(cursor.fetchone())

    def discard(self, job: SemanticIndexJob) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE app_semantic_index_jobs SET status = 'superseded', updated_at = now() "
                    "WHERE id = %s AND status = 'processing'",
                    (job.id,),
                )

    def mark_ready(
        self,
        job: SemanticIndexJob,
        chunks: list[SemanticChunk],
        *,
        model: str | None,
        dimension: int,
    ) -> bool:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE app_semantic_indexes
                    SET status = 'ready', indexed_content_version = %s,
                        embedding_model = %s, embedding_dimension = %s,
                        failure_category = NULL, recovery_direction = NULL,
                        active_job_id = NULL, updated_at = now()
                    WHERE note_id = %s AND user_id = %s
                      AND content_version = %s AND active_job_id = %s
                    """,
                    (
                        job.content_version,
                        model,
                        dimension,
                        job.note_id,
                        job.owner_id,
                        job.content_version,
                        job.id,
                    ),
                )
                if cursor.rowcount != 1:
                    cursor.execute(
                        "UPDATE app_semantic_index_jobs "
                        "SET status = 'superseded', updated_at = now() "
                        "WHERE id = %s",
                        (job.id,),
                    )
                    return False
                for chunk in chunks:
                    cursor.execute(
                        """
                        INSERT INTO app_semantic_chunks
                            (id, note_id, user_id, content_version, chunk_index,
                             title, text, source_start, source_end, embedding)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
                        """,
                        (
                            uuid4(),
                            chunk.note_id,
                            chunk.owner_id,
                            chunk.content_version,
                            chunk.chunk_index,
                            chunk.title,
                            chunk.text,
                            chunk.source_start,
                            chunk.source_end,
                            _vector_literal(chunk.embedding),
                        ),
                    )
                cursor.execute(
                    "UPDATE app_semantic_index_jobs SET status = 'completed', updated_at = now() "
                    "WHERE id = %s",
                    (job.id,),
                )
                return True

    def mark_failed(
        self,
        job: SemanticIndexJob,
        *,
        status: Literal["failed", "unavailable"],
        category: str,
        recovery_direction: str,
    ) -> bool:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE app_semantic_indexes
                    SET status = %s, indexed_content_version = NULL,
                        embedding_model = NULL, embedding_dimension = NULL,
                        failure_category = %s, recovery_direction = %s,
                        active_job_id = NULL, updated_at = now()
                    WHERE note_id = %s AND user_id = %s
                      AND content_version = %s AND active_job_id = %s
                    """,
                    (
                        status,
                        category,
                        recovery_direction,
                        job.note_id,
                        job.owner_id,
                        job.content_version,
                        job.id,
                    ),
                )
                if cursor.rowcount != 1:
                    cursor.execute(
                        "UPDATE app_semantic_index_jobs "
                        "SET status = 'superseded', updated_at = now() "
                        "WHERE id = %s",
                        (job.id,),
                    )
                    return False
                cursor.execute(
                    "UPDATE app_semantic_index_jobs SET status = 'failed', updated_at = now() "
                    "WHERE id = %s",
                    (job.id,),
                )
                cursor.execute(
                    "DELETE FROM app_semantic_chunks WHERE note_id = %s AND user_id = %s",
                    (job.note_id, job.owner_id),
                )
                return True


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(format(value, ".17g") for value in vector) + "]"


def embedding_vector_from_result(
    result: AIResult,
    *,
    expected_dimension: int | None,
) -> tuple[tuple[float, ...] | None, str | None, str | None]:
    if result.failure is not None:
        return None, result.failure.category, result.failure.recovery_direction
    payload = result.payload or {}
    raw_vector = payload.get("vector")
    if not isinstance(raw_vector, Sequence) or isinstance(raw_vector, (str, bytes, bytearray)):
        return None, "incompatible_response", "检查 Embedding 服务的返回格式后重试"
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in raw_vector):
        return None, "incompatible_response", "检查 Embedding 服务的返回格式后重试"
    vector = tuple(float(value) for value in raw_vector)
    declared = payload.get("dimension")
    if (
        not vector
        or not all(math.isfinite(value) for value in vector)
        or (declared is not None and declared != len(vector))
    ):
        return None, "incompatible_response", "检查 Embedding 服务的返回格式后重试"
    if expected_dimension is not None and len(vector) != expected_dimension:
        return None, "dimension_mismatch", "将 Embedding 配置维度与服务实际维度调整一致后重试"
    return vector, None, None


class SemanticIndexWorker:
    """Process durable jobs without allowing stale work to publish vectors."""

    def __init__(
        self,
        note_store: NoteStore,
        index_store: SemanticIndexStore,
        *,
        adapter_for_user,
        config_for_user,
        offline: bool,
        runtime_metrics: RuntimeMetricsSink | None = None,
    ) -> None:
        self._note_store = note_store
        self._index_store = index_store
        self._adapter_for_user = adapter_for_user
        self._config_for_user = config_for_user
        self._offline = offline
        self._runtime_metrics = runtime_metrics

    def process_next(self, owner_id: UUID | None = None) -> bool:
        job = self._index_store.claim_next(owner_id)
        if job is None:
            return False
        note = self._note_store.get_for_owner(job.note_id, job.owner_id)
        if note is None or note.content_version != job.content_version:
            self._index_store.discard(job)
            return True

        try:
            config = self._config_for_user(job.owner_id)
            expected_dimension = config.dimension if config is not None else None
            model = config.model if config is not None else (
                "offline_test" if self._offline else None
            )
            adapter: AIAdapter = self._adapter_for_user(job.owner_id)
            chunks: list[SemanticChunk] = []
            dimension: int | None = None
            for chunk_index, (source_start, source_end, text) in enumerate(
                _split_body_into_chunks(job.body)
            ):
                started = perf_counter()
                try:
                    result = adapter.invoke({"text": text})
                except Exception:
                    result = safe_failure(
                        "embedding",
                        "unavailable",
                        deterministic=self._offline,
                    )
                if not isinstance(result, AIResult):
                    result = safe_failure(
                        "embedding",
                        "incompatible_response",
                        deterministic=self._offline,
                    )
                vector, category, recovery = embedding_vector_from_result(
                    result, expected_dimension=expected_dimension
                )
                if self._runtime_metrics is not None:
                    try:
                        self._runtime_metrics.record_ai(
                            "embedding",
                            succeeded=vector is not None,
                            elapsed_ms=elapsed_milliseconds(started),
                            failure_category=category,
                        )
                    except Exception:
                        logger.warning("runtime AI metric recording is unavailable")
                if vector is None:
                    failure_category = category or "unavailable"
                    self._index_store.mark_failed(
                        job,
                        status=(
                            "unavailable"
                            if failure_category in {"not_configured", "unavailable"}
                            else "failed"
                        ),
                        category=failure_category,
                        recovery_direction=recovery or "检查 Embedding 服务配置后重试",
                    )
                    return True
                if dimension is None:
                    dimension = len(vector)
                elif dimension != len(vector):
                    self._index_store.mark_failed(
                        job,
                        status="failed",
                        category="dimension_mismatch",
                        recovery_direction="Embedding 各片段返回的向量维度不一致，请修正服务后重试",
                    )
                    return True
                chunks.append(
                    SemanticChunk(
                        note_id=job.note_id,
                        owner_id=job.owner_id,
                        content_version=job.content_version,
                        chunk_index=chunk_index,
                        title=job.title,
                        text=text,
                        source_start=source_start,
                        source_end=source_end,
                        embedding=vector,
                    )
                )
            current = self._note_store.get_for_owner(job.note_id, job.owner_id)
            if current is None or current.content_version != job.content_version:
                self._index_store.discard(job)
                return True
            self._index_store.mark_ready(
                job,
                chunks,
                model=model,
                dimension=dimension or 0,
            )
        except Exception:
            self._index_store.mark_failed(
                job,
                status="failed",
                category="unavailable",
                recovery_direction="检查 Embedding 服务配置和网络连接后重试",
            )
        return True

    def drain(self, owner_id: UUID | None = None) -> int:
        processed = 0
        while self.process_next(owner_id):
            processed += 1
        return processed
