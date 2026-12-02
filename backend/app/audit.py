"""Safe audit events for security and operations without retaining private content."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import RLock
from typing import Literal, Protocol
from uuid import UUID, uuid4

from .config import Settings

AuditOutcome = Literal["success", "failure"]

_SAFE_METADATA_KEYS = frozenset(
    {
        "capability",
        "failure_category",
        "status",
        "test_kind",
        "resource_type",
        "resource_id",
        "reason",
        "http_status",
        "retryable",
    }
)
_SAFE_METADATA_VALUES = {
    "capability": frozenset({"ocr", "embedding", "llm"}),
    "failure_category": frozenset(
        {
            "not_configured",
            "authentication",
            "quota",
            "connection",
            "network_timeout",
            "invalid_parameters",
            "incompatible_response",
            "dimension_mismatch",
            "configuration_protection",
            "unavailable",
        }
    ),
    "status": frozenset({"available", "unavailable", "queued"}),
    "test_kind": frozenset({"deterministic", "real"}),
    "resource_type": frozenset(
        {"account", "audit_event", "session", "semantic_index", "notes", "drafts", "sessions"}
    ),
    "reason": frozenset(
        {
            "ACCOUNT_ALREADY_EXISTS",
            "ACCOUNT_NOT_FOUND",
            "ACCOUNT_DISABLED",
            "INVALID_CREDENTIALS",
            "AUTHENTICATION_REQUIRED",
            "INVALID_SESSION",
            "ADMIN_REQUIRED",
            "DRAFT_NOT_FOUND",
            "INVALID_DRAFT_TRANSITION",
            "NOTE_NOT_FOUND",
            "CATEGORY_NOT_FOUND",
            "TAG_NOT_FOUND",
            "TAG_NAME_ALREADY_EXISTS",
            "AI_CONFIG_NOT_FOUND",
            "API_KEY_REQUIRED",
            "INVALID_AI_CONFIGURATION",
            "SEMANTIC_INDEX_NOT_RETRYABLE",
        }
    ),
}
_SAFE_IDENTIFIER_VALUES = frozenset(
    {
        "anonymous",
        "unknown",
        "accounts",
        "observability",
        "audit_events",
        "ocr",
        "embedding",
        "llm",
        "chat.note.create",
        "chat.note.update",
        "auth.login",
        "auth.logout",
        "admin.accounts.list",
        "admin.account.view",
        "admin.content.view",
        "admin.audit.view",
        "admin.account.enable",
        "admin.account.disable",
        "admin.session.reset",
        "admin.observability.view",
        "ai.configuration.update",
        "ai.configuration.delete",
        "ai.configuration.test",
        "semantic_index.retry",
    }
)


def _now() -> datetime:
    return datetime.now(UTC)


def _safe_identifier(value: str) -> str:
    candidate = str(value).strip()
    if candidate in _SAFE_IDENTIFIER_VALUES:
        return candidate
    try:
        UUID(candidate)
    except (ValueError, AttributeError):
        return "redacted"
    return candidate


def _new_event(
    *,
    actor: str,
    action: str,
    object_id: str,
    outcome: AuditOutcome,
    metadata: Mapping[str, object] | None,
) -> AuditEvent:
    return AuditEvent(
        id=uuid4(),
        actor=_safe_identifier(actor),
        occurred_at=_now(),
        action=_safe_identifier(action),
        object_id=_safe_identifier(object_id),
        outcome=outcome,
        metadata=safe_metadata(metadata),
    )


def safe_metadata(metadata: Mapping[str, object] | None) -> dict[str, object]:
    """Keep only a small allow-list of scalar operational metadata."""

    if metadata is None:
        return {}
    safe: dict[str, object] = {}
    for key, value in metadata.items():
        if key not in _SAFE_METADATA_KEYS:
            continue
        if key == "resource_id" and isinstance(value, str):
            safe[key] = _safe_identifier(value)
        elif isinstance(value, bool):
            safe[key] = value
        elif isinstance(value, int):
            safe[key] = value
        elif isinstance(value, float) and math.isfinite(value):
            safe[key] = value
        elif isinstance(value, str):
            safe[key] = (
                value if value in _SAFE_METADATA_VALUES.get(key, frozenset()) else "redacted"
            )
    return safe


@dataclass(frozen=True)
class AuditEvent:
    id: UUID
    actor: str
    occurred_at: datetime
    action: str
    object_id: str
    outcome: AuditOutcome
    metadata: dict[str, object]

    def to_payload(self) -> dict[str, object]:
        return {
            "id": str(self.id),
            "actor": self.actor,
            "time": self.occurred_at.isoformat(),
            "action": self.action,
            "object_id": self.object_id,
            "outcome": self.outcome,
            "metadata": safe_metadata(self.metadata),
        }


class AuditStore(Protocol):
    def record(
        self,
        *,
        actor: str,
        action: str,
        object_id: str,
        outcome: AuditOutcome,
        metadata: Mapping[str, object] | None = None,
    ) -> AuditEvent: ...

    def list_recent(self, limit: int) -> list[AuditEvent]: ...

    def list_for_account(self, user_id: UUID, limit: int) -> list[AuditEvent]: ...


class InMemoryAuditStore:
    """Bounded test store mirroring the production audit contract."""

    def __init__(self, *, max_events: int = 2000) -> None:
        self._lock = RLock()
        self._max_events = max_events
        self._events: list[AuditEvent] = []

    def record(
        self,
        *,
        actor: str,
        action: str,
        object_id: str,
        outcome: AuditOutcome,
        metadata: Mapping[str, object] | None = None,
    ) -> AuditEvent:
        event = _new_event(
            actor=actor,
            action=action,
            object_id=object_id,
            outcome=outcome,
            metadata=metadata,
        )
        with self._lock:
            self._events.append(event)
            if len(self._events) > self._max_events:
                del self._events[: -self._max_events]
        return event

    def list_recent(self, limit: int) -> list[AuditEvent]:
        with self._lock:
            return list(reversed(self._events[-limit:]))

    def list_for_account(self, user_id: UUID, limit: int) -> list[AuditEvent]:
        with self._lock:
            return [
                event
                for event in reversed(self._events)
                if event.actor == str(user_id) or event.object_id == str(user_id)
            ][:limit]


class PostgresAuditStore:
    """PostgreSQL-backed audit store containing only safe event fields."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _connect(self):
        try:
            import psycopg
        except ImportError as exc:  # pragma: no cover - startup dependency boundary
            raise RuntimeError("database driver is unavailable") from exc
        return psycopg.connect(
            self._settings.database_url,
            connect_timeout=int(self._settings.db_connect_timeout_seconds),
        )

    @staticmethod
    def _event(row: Sequence[object]) -> AuditEvent:
        metadata = row[6]
        decoded = metadata if isinstance(metadata, Mapping) else {}
        return AuditEvent(
            id=UUID(str(row[0])),
            actor=_safe_identifier(str(row[1])),
            occurred_at=row[2],
            action=_safe_identifier(str(row[3])),
            object_id=_safe_identifier(str(row[4])),
            outcome=str(row[5]),  # type: ignore[arg-type]
            metadata=safe_metadata(decoded),
        )

    def record(
        self,
        *,
        actor: str,
        action: str,
        object_id: str,
        outcome: AuditOutcome,
        metadata: Mapping[str, object] | None = None,
    ) -> AuditEvent:
        event = _new_event(
            actor=actor,
            action=action,
            object_id=object_id,
            outcome=outcome,
            metadata=metadata,
        )
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO app_audit_events
                        (id, actor, occurred_at, action, object_id, outcome, metadata)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    (
                        event.id,
                        event.actor,
                        event.occurred_at,
                        event.action,
                        event.object_id,
                        event.outcome,
                        json.dumps(event.metadata, ensure_ascii=False, separators=(",", ":")),
                    ),
                )
        return event

    def list_recent(self, limit: int) -> list[AuditEvent]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, actor, occurred_at, action, object_id, outcome, metadata
                    FROM app_audit_events
                    ORDER BY occurred_at DESC, id DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
                rows = cursor.fetchall()
        return [self._event(row) for row in rows]

    def list_for_account(self, user_id: UUID, limit: int) -> list[AuditEvent]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """SELECT id, actor, occurred_at, action, object_id, outcome, metadata
                       FROM app_audit_events WHERE actor = %s OR object_id = %s
                       ORDER BY occurred_at DESC, id DESC LIMIT %s""",
                    (str(user_id), str(user_id), limit),
                )
                return [self._event(row) for row in cursor.fetchall()]
