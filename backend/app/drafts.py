"""User-owned image drafts, OCR attempts, and application image storage."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Literal, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import Settings
from .errors import PublicApiError

ImageContentType = Literal["image/png", "image/jpeg", "image/webp", "image/gif"]
OCRAttemptStatus = Literal["success", "failed"]
DraftStatus = Literal["draft", "formalized"]

ALLOWED_IMAGE_TYPES: frozenset[str] = frozenset(
    {"image/png", "image/jpeg", "image/webp", "image/gif"}
)


class DraftNotFound(PublicApiError):
    def __init__(self) -> None:
        super().__init__(404, "DRAFT_NOT_FOUND", "the requested note draft was not found")


class UnsupportedImageType(PublicApiError):
    def __init__(self) -> None:
        super().__init__(
            415,
            "UNSUPPORTED_IMAGE_TYPE",
            "only PNG, JPEG, WebP, or GIF images are supported",
        )


class ImageTooLarge(PublicApiError):
    def __init__(self) -> None:
        super().__init__(
            413,
            "IMAGE_TOO_LARGE",
            "the uploaded image exceeds the configured size limit",
        )


class InvalidDraftTransition(PublicApiError):
    def __init__(self, message: str = "the draft transition is not valid") -> None:
        super().__init__(409, "INVALID_DRAFT_TRANSITION", message)


class DraftEditInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, max_length=100_000)

    @model_validator(mode="after")
    def require_an_edit(self) -> DraftEditInput:
        if self.title is None and self.body is None:
            raise ValueError("at least one draft field is required")
        if self.title is not None:
            normalized = self.title.strip()
            if not normalized:
                raise ValueError("title cannot be blank")
            self.title = normalized
        if self.body is not None and not self.body.strip():
            raise ValueError("body cannot be blank")
        return self


class FormalizeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, max_length=100_000)
    category_id: UUID | None = None
    tag_ids: list[UUID] | None = None

    @model_validator(mode="after")
    def normalize_values(self) -> FormalizeInput:
        if self.title is not None:
            normalized = self.title.strip()
            if not normalized:
                raise ValueError("title cannot be blank")
            self.title = normalized
        if self.body is not None and not self.body.strip():
            raise ValueError("body cannot be blank")
        if self.tag_ids is not None and len(self.tag_ids) != len(set(self.tag_ids)):
            raise ValueError("tag_ids cannot contain duplicates")
        return self


@dataclass(frozen=True)
class ImageAsset:
    id: UUID
    owner_id: UUID
    storage_key: str
    original_filename: str
    content_type: str
    size: int
    sha256: str


@dataclass(frozen=True)
class OCRAttempt:
    id: UUID
    owner_id: UUID
    draft_id: UUID
    status: OCRAttemptStatus
    raw_text: str | None
    blocks: list[dict[str, object]] | None
    failure_category: str | None
    recovery_direction: str | None
    created_at: datetime


@dataclass(frozen=True)
class NoteDraft:
    id: UUID
    owner_id: UUID
    title: str
    review_body: str
    status: DraftStatus
    image: ImageAsset
    latest_ocr: OCRAttempt | None
    formal_note_id: UUID | None
    created_at: datetime
    updated_at: datetime


class ImageStorage(Protocol):
    def save_for_owner(
        self,
        owner_id: UUID,
        filename: str,
        content_type: str,
        content: bytes,
    ) -> ImageAsset: ...

    def read_for_owner(self, owner_id: UUID, image: ImageAsset) -> bytes | None: ...

    def delete_for_owner(self, owner_id: UUID, image: ImageAsset) -> bool: ...


class DraftStore(Protocol):
    def create_for_owner(self, owner_id: UUID, image: ImageAsset) -> NoteDraft: ...

    def list_for_owner(self, owner_id: UUID) -> list[NoteDraft]: ...

    def get_for_owner(self, draft_id: UUID, owner_id: UUID) -> NoteDraft | None: ...

    def get_formalized_for_note(self, note_id: UUID, owner_id: UUID) -> NoteDraft | None: ...

    def update_review(
        self,
        draft_id: UUID,
        owner_id: UUID,
        *,
        title: str | None = None,
        body: str | None = None,
    ) -> NoteDraft | None: ...

    def record_ocr(
        self,
        draft_id: UUID,
        owner_id: UUID,
        *,
        status: OCRAttemptStatus,
        raw_text: str | None,
        blocks: list[dict[str, object]] | None,
        failure_category: str | None,
        recovery_direction: str | None,
    ) -> NoteDraft | None: ...

    def latest_successful_ocr(
        self, draft_id: UUID, owner_id: UUID
    ) -> OCRAttempt | None: ...

    def mark_formalized(
        self, draft_id: UUID, owner_id: UUID, formal_note_id: UUID
    ) -> NoteDraft | None: ...

    def delete_for_owner(self, draft_id: UUID, owner_id: UUID) -> bool: ...


def image_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def validate_uploaded_image(
    *, content_type: str | None, filename: str | None, content: bytes, max_bytes: int
) -> tuple[str, str]:
    normalized_type = (content_type or "").lower().split(";", 1)[0].strip()
    if normalized_type not in ALLOWED_IMAGE_TYPES:
        raise UnsupportedImageType()
    if not content or len(content) > max_bytes:
        raise ImageTooLarge() if len(content) > max_bytes else UnsupportedImageType()

    # Check the bytes when a known signature is available, while keeping the
    # content-type boundary authoritative for provider-specific image variants.
    signatures: dict[str, tuple[bytes, ...]] = {
        "image/png": (b"\x89PNG\r\n\x1a\n",),
        "image/jpeg": (b"\xff\xd8\xff",),
        "image/gif": (b"GIF87a", b"GIF89a"),
        "image/webp": (b"RIFF",),
    }
    if normalized_type != "image/webp" and not content.startswith(signatures[normalized_type]):
        raise UnsupportedImageType()
    if normalized_type == "image/webp" and (
        not content.startswith(b"RIFF") or content[8:12] != b"WEBP"
    ):
        raise UnsupportedImageType()
    safe_filename = Path(filename or "image").name
    if not safe_filename or safe_filename in {".", ".."}:
        safe_filename = "image"
    return normalized_type, safe_filename[:255]


class InMemoryImageStorage:
    """User-owned image bytes for the deterministic test environment."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._assets: dict[UUID, tuple[ImageAsset, bytes]] = {}

    def save_for_owner(
        self,
        owner_id: UUID,
        filename: str,
        content_type: str,
        content: bytes,
    ) -> ImageAsset:
        asset = ImageAsset(
            id=uuid4(),
            owner_id=owner_id,
            storage_key=f"memory/{uuid4().hex}",
            original_filename=filename,
            content_type=content_type,
            size=len(content),
            sha256=image_sha256(content),
        )
        with self._lock:
            self._assets[asset.id] = (asset, bytes(content))
        return asset

    def read_for_owner(self, owner_id: UUID, image: ImageAsset) -> bytes | None:
        with self._lock:
            stored = self._assets.get(image.id)
        if stored is None or stored[0].owner_id != owner_id:
            return None
        return stored[1]

    def delete_for_owner(self, owner_id: UUID, image: ImageAsset) -> bool:
        with self._lock:
            stored = self._assets.get(image.id)
            if stored is None or stored[0].owner_id != owner_id:
                return False
            del self._assets[image.id]
            return True


class FileImageStorage:
    """Persistent application storage; filenames never come from user input."""

    def __init__(self, settings: Settings) -> None:
        self._root = Path(settings.storage_root) / "images"

    def save_for_owner(
        self,
        owner_id: UUID,
        filename: str,
        content_type: str,
        content: bytes,
    ) -> ImageAsset:
        image_id = uuid4()
        storage_key = f"images/{image_id.hex}.bin"
        path = self._root / f"{image_id.hex}.bin"
        self._root.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        descriptor = os.open(path, flags)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(content)
        finally:
            if descriptor != -1:
                os.close(descriptor)
        return ImageAsset(
            id=image_id,
            owner_id=owner_id,
            storage_key=storage_key,
            original_filename=filename,
            content_type=content_type,
            size=len(content),
            sha256=image_sha256(content),
        )

    def read_for_owner(self, owner_id: UUID, image: ImageAsset) -> bytes | None:
        if image.owner_id != owner_id:
            return None
        path = self._root / Path(image.storage_key).name
        try:
            return path.read_bytes()
        except OSError:
            return None

    def delete_for_owner(self, owner_id: UUID, image: ImageAsset) -> bool:
        if image.owner_id != owner_id:
            return False
        path = self._root / Path(image.storage_key).name
        try:
            path.unlink()
        except FileNotFoundError:
            return False
        except OSError:
            return False
        return True


def _sort_drafts(drafts: list[NoteDraft]) -> list[NoteDraft]:
    return sorted(drafts, key=lambda draft: (-draft.updated_at.timestamp(), str(draft.id)))


class InMemoryDraftStore:
    """Deterministic user-owned draft/OCR store for ``app_env=test``."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._drafts: dict[UUID, NoteDraft] = {}
        self._ocr_attempts: dict[UUID, OCRAttempt] = {}

    def create_for_owner(self, owner_id: UUID, image: ImageAsset) -> NoteDraft:
        now = datetime.now(UTC)
        filename = Path(image.original_filename).stem.strip()[:200]
        draft = NoteDraft(
            id=uuid4(),
            owner_id=owner_id,
            title=filename or "图片笔记草稿",
            review_body="",
            status="draft",
            image=image,
            latest_ocr=None,
            formal_note_id=None,
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._drafts[draft.id] = draft
        return draft

    def list_for_owner(self, owner_id: UUID) -> list[NoteDraft]:
        with self._lock:
            drafts = [draft for draft in self._drafts.values() if draft.owner_id == owner_id]
        return _sort_drafts(drafts)

    def get_for_owner(self, draft_id: UUID, owner_id: UUID) -> NoteDraft | None:
        with self._lock:
            draft = self._drafts.get(draft_id)
            if draft is None or draft.owner_id != owner_id:
                return None
            return draft

    def get_formalized_for_note(self, note_id: UUID, owner_id: UUID) -> NoteDraft | None:
        with self._lock:
            return next(
                (
                    draft
                    for draft in self._drafts.values()
                    if draft.formal_note_id == note_id and draft.owner_id == owner_id
                ),
                None,
            )

    def update_review(
        self,
        draft_id: UUID,
        owner_id: UUID,
        *,
        title: str | None = None,
        body: str | None = None,
    ) -> NoteDraft | None:
        with self._lock:
            current = self._drafts.get(draft_id)
            if current is None or current.owner_id != owner_id:
                return None
            updated = replace(
                current,
                title=title if title is not None else current.title,
                review_body=body if body is not None else current.review_body,
                updated_at=datetime.now(UTC),
            )
            self._drafts[draft_id] = updated
            return updated

    def latest_successful_ocr(self, draft_id: UUID, owner_id: UUID) -> OCRAttempt | None:
        with self._lock:
            attempts = [
                attempt
                for attempt in self._ocr_attempts.values()
                if attempt.draft_id == draft_id
                and attempt.owner_id == owner_id
                and attempt.status == "success"
            ]
        return max(
            attempts,
            key=lambda attempt: (attempt.created_at, str(attempt.id)),
            default=None,
        )

    def record_ocr(
        self,
        draft_id: UUID,
        owner_id: UUID,
        *,
        status: OCRAttemptStatus,
        raw_text: str | None,
        blocks: list[dict[str, object]] | None,
        failure_category: str | None,
        recovery_direction: str | None,
    ) -> NoteDraft | None:
        with self._lock:
            current = self._drafts.get(draft_id)
            if current is None or current.owner_id != owner_id:
                return None
            attempt = OCRAttempt(
                id=uuid4(),
                owner_id=owner_id,
                draft_id=draft_id,
                status=status,
                raw_text=raw_text,
                blocks=blocks,
                failure_category=failure_category,
                recovery_direction=recovery_direction,
                created_at=datetime.now(UTC),
            )
            updated = replace(current, latest_ocr=attempt, updated_at=attempt.created_at)
            self._ocr_attempts[attempt.id] = attempt
            self._drafts[draft_id] = updated
            return updated

    def mark_formalized(
        self, draft_id: UUID, owner_id: UUID, formal_note_id: UUID
    ) -> NoteDraft | None:
        with self._lock:
            current = self._drafts.get(draft_id)
            if current is None or current.owner_id != owner_id:
                return None
            updated = replace(
                current,
                status="formalized",
                formal_note_id=formal_note_id,
                updated_at=datetime.now(UTC),
            )
            self._drafts[draft_id] = updated
            return updated

    def delete_for_owner(self, draft_id: UUID, owner_id: UUID) -> bool:
        with self._lock:
            current = self._drafts.get(draft_id)
            if current is None or current.owner_id != owner_id:
                return False
            del self._drafts[draft_id]
            self._ocr_attempts = {
                attempt_id: attempt
                for attempt_id, attempt in self._ocr_attempts.items()
                if attempt.draft_id != draft_id or attempt.owner_id != owner_id
            }
            return True


class PostgresDraftStore:
    """PostgreSQL-backed draft and OCR metadata store."""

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
    def _attempt(row: tuple[object, ...] | None) -> OCRAttempt | None:
        if row is None or row[12] is None:
            return None
        return OCRAttempt(
            id=UUID(str(row[12])),
            owner_id=UUID(str(row[1])),
            draft_id=UUID(str(row[0])),
            status=str(row[13]),  # type: ignore[arg-type]
            raw_text=str(row[14]) if row[14] is not None else None,
            blocks=row[15],
            failure_category=str(row[16]) if row[16] is not None else None,
            recovery_direction=str(row[17]) if row[17] is not None else None,
            created_at=row[18],
        )

    @classmethod
    def _draft(cls, row: tuple[object, ...]) -> NoteDraft:
        image = ImageAsset(
            id=UUID(str(row[6])),
            owner_id=UUID(str(row[1])),
            storage_key=str(row[7]),
            original_filename=str(row[8]),
            content_type=str(row[9]),
            size=int(row[10]),
            sha256=str(row[11]),
        )
        attempt = cls._attempt(row)
        return NoteDraft(
            id=UUID(str(row[0])),
            owner_id=UUID(str(row[1])),
            title=str(row[2]),
            review_body=str(row[3]),
            status=str(row[4]),  # type: ignore[arg-type]
            image=image,
            latest_ocr=attempt,
            formal_note_id=UUID(str(row[5])) if row[5] is not None else None,
            created_at=row[19],
            updated_at=row[20],
        )

    @staticmethod
    def _select() -> str:
        return """
            SELECT d.id, d.user_id, d.title, d.review_body, d.status, d.formal_note_id,
                   d.image_id, d.image_storage_key, d.image_original_filename,
                   d.image_content_type, d.image_size, d.image_sha256,
                   r.id, r.status, r.raw_text, r.blocks, r.failure_category,
                   r.recovery_direction, r.created_at, d.created_at, d.updated_at
            FROM app_note_drafts d
            LEFT JOIN app_ocr_results r ON r.id = d.latest_ocr_result_id
        """

    def create_for_owner(self, owner_id: UUID, image: ImageAsset) -> NoteDraft:
        draft_id = uuid4()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO app_note_drafts
                        (id, user_id, title, review_body, image_id, image_storage_key,
                         image_original_filename, image_content_type, image_size, image_sha256)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        draft_id,
                        owner_id,
                        Path(image.original_filename).stem[:200] or "图片笔记草稿",
                        "",
                        image.id,
                        image.storage_key,
                        image.original_filename,
                        image.content_type,
                        image.size,
                        image.sha256,
                    ),
                )
        draft = self.get_for_owner(draft_id, owner_id)
        if draft is None:  # pragma: no cover - defensive database boundary
            raise RuntimeError("created draft could not be read")
        return draft

    def list_for_owner(self, owner_id: UUID) -> list[NoteDraft]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    self._select() + " WHERE d.user_id = %s ORDER BY d.updated_at DESC, d.id ASC",
                    (owner_id,),
                )
                return [self._draft(row) for row in cursor.fetchall()]

    def get_for_owner(self, draft_id: UUID, owner_id: UUID) -> NoteDraft | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    self._select() + " WHERE d.id = %s AND d.user_id = %s",
                    (draft_id, owner_id),
                )
                row = cursor.fetchone()
        return None if row is None else self._draft(row)

    def get_formalized_for_note(self, note_id: UUID, owner_id: UUID) -> NoteDraft | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    self._select()
                    + " WHERE d.formal_note_id = %s AND d.user_id = %s",
                    (note_id, owner_id),
                )
                row = cursor.fetchone()
        return None if row is None else self._draft(row)

    def update_review(
        self,
        draft_id: UUID,
        owner_id: UUID,
        *,
        title: str | None = None,
        body: str | None = None,
    ) -> NoteDraft | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE app_note_drafts
                    SET title = COALESCE(%s, title), review_body = COALESCE(%s, review_body),
                        updated_at = now()
                    WHERE id = %s AND user_id = %s
                    """,
                    (title, body, draft_id, owner_id),
                )
        return self.get_for_owner(draft_id, owner_id)

    def record_ocr(
        self,
        draft_id: UUID,
        owner_id: UUID,
        *,
        status: OCRAttemptStatus,
        raw_text: str | None,
        blocks: list[dict[str, object]] | None,
        failure_category: str | None,
        recovery_direction: str | None,
    ) -> NoteDraft | None:
        attempt_id = uuid4()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO app_ocr_results
                        (id, draft_id, user_id, status, raw_text, blocks,
                         failure_category, recovery_direction)
                    SELECT %s, id, user_id, %s, %s, %s, %s, %s
                    FROM app_note_drafts
                    WHERE id = %s AND user_id = %s
                    """,
                    (
                        attempt_id,
                        status,
                        raw_text,
                        _jsonb(blocks),
                        failure_category,
                        recovery_direction,
                        draft_id,
                        owner_id,
                    ),
                )
                if cursor.rowcount != 1:
                    return None
                cursor.execute(
                    """
                    UPDATE app_note_drafts
                    SET latest_ocr_result_id = %s, updated_at = now()
                    WHERE id = %s AND user_id = %s
                    """,
                    (attempt_id, draft_id, owner_id),
                )
        return self.get_for_owner(draft_id, owner_id)

    def latest_successful_ocr(self, draft_id: UUID, owner_id: UUID) -> OCRAttempt | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, draft_id, user_id, status, raw_text, blocks,
                           failure_category, recovery_direction, created_at
                    FROM app_ocr_results
                    WHERE draft_id = %s AND user_id = %s AND status = 'success'
                    ORDER BY created_at DESC, id DESC
                    LIMIT 1
                    """,
                    (draft_id, owner_id),
                )
                row = cursor.fetchone()
        if row is None:
            return None
        return OCRAttempt(
            id=UUID(str(row[0])),
            draft_id=UUID(str(row[1])),
            owner_id=UUID(str(row[2])),
            status="success",
            raw_text=str(row[4]) if row[4] is not None else None,
            blocks=row[5],
            failure_category=str(row[6]) if row[6] is not None else None,
            recovery_direction=str(row[7]) if row[7] is not None else None,
            created_at=row[8],
        )

    def mark_formalized(
        self, draft_id: UUID, owner_id: UUID, formal_note_id: UUID
    ) -> NoteDraft | None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE app_note_drafts
                    SET status = 'formalized', formal_note_id = %s, updated_at = now()
                    WHERE id = %s AND user_id = %s
                    """,
                    (formal_note_id, draft_id, owner_id),
                )
        return self.get_for_owner(draft_id, owner_id)

    def delete_for_owner(self, draft_id: UUID, owner_id: UUID) -> bool:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    DELETE FROM app_note_drafts
                    WHERE id = %s AND user_id = %s
                    RETURNING id
                    """,
                    (draft_id, owner_id),
                )
                return cursor.fetchone() is not None


def _jsonb(value: object) -> object:
    if value is None:
        return None
    try:
        from psycopg.types.json import Jsonb
    except ImportError:  # pragma: no cover
        return value
    return Jsonb(value)
