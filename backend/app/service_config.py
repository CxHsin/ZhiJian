"""User-owned AI service configuration and API-key protection."""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import RLock
from typing import Literal, Protocol
from urllib.parse import urlparse
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .ai import CAPABILITIES, Capability, FailureCategory, ServiceConfig
from .config import Settings
from .errors import PublicApiError

MASKED_API_KEY = "********"


class ProtectionKeyProvider(Protocol):
    """Resolve the local configuration-protection key from a secure source."""

    def get_key(self) -> bytes: ...


class ProtectionKeyUnavailable(PublicApiError):
    def __init__(self) -> None:
        super().__init__(
            503,
            "CONFIG_PROTECTION_UNAVAILABLE",
            "AI service configuration protection is unavailable",
        )


class AIConfigNotFound(PublicApiError):
    def __init__(self) -> None:
        super().__init__(404, "AI_CONFIG_NOT_FOUND", "the requested AI configuration was not found")


class APIKeyRequired(PublicApiError):
    def __init__(self) -> None:
        super().__init__(422, "API_KEY_REQUIRED", "an API Key is required for a new configuration")


class InvalidAIConfig(PublicApiError):
    def __init__(self) -> None:
        super().__init__(422, "INVALID_AI_CONFIGURATION", "the AI service configuration is invalid")


class SecretDecryptionFailed(Exception):
    """Internal marker; never crosses the HTTP boundary."""


class EnvironmentProtectionKeyProvider:
    """Headless/container provider backed by an injected environment Secret."""

    def __init__(self, settings: Settings) -> None:
        self._environment_name = settings.config_protection_key_env_var

    def get_key(self) -> bytes:
        value = os.environ.get(self._environment_name)
        if not value or not value.strip():
            raise ProtectionKeyUnavailable()
        return value.encode("utf-8")


class KeyringProtectionKeyProvider:
    """Desktop provider backed by the operating system's configured keyring."""

    def __init__(self, settings: Settings) -> None:
        self._service_name = settings.config_protection_key_service
        self._account_name = settings.config_protection_key_account

    def get_key(self) -> bytes:
        try:
            import keyring

            value = keyring.get_password(self._service_name, self._account_name)
        except Exception as exc:
            raise ProtectionKeyUnavailable() from exc
        if not value or not value.strip():
            raise ProtectionKeyUnavailable()
        return value.encode("utf-8")


class DefaultProtectionKeyProvider:
    """Select OS secure storage for local runs and environment Secret otherwise."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._keyring = KeyringProtectionKeyProvider(settings)
        self._environment = EnvironmentProtectionKeyProvider(settings)

    def get_key(self) -> bytes:
        if self._settings.app_env == "development":
            return self._keyring.get_key()
        return self._environment.get_key()


class EphemeralTestProtectionKeyProvider:
    """Explicit test-only key source; never selected for production environments."""

    def __init__(self) -> None:
        self._key = secrets.token_bytes(32)

    def get_key(self) -> bytes:
        return self._key


def _cipher_key(raw_key: bytes) -> bytes:
    if not isinstance(raw_key, bytes) or not raw_key:
        raise ProtectionKeyUnavailable()
    return hashlib.sha256(raw_key).digest()


def _aad(user_id: UUID, capability: Capability) -> bytes:
    return f"zhijian:ai-config:{user_id}:{capability}".encode("ascii")


def encrypt_api_key(
    api_key: str, *, user_id: UUID, capability: Capability, key_provider: ProtectionKeyProvider
) -> bytes:
    """Encrypt one API Key with authenticated user/capability-bound associated data."""

    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        nonce = secrets.token_bytes(12)
        ciphertext = AESGCM(_cipher_key(key_provider.get_key())).encrypt(
            nonce,
            api_key.encode("utf-8"),
            _aad(user_id, capability),
        )
        return b"v1:" + base64.urlsafe_b64encode(nonce + ciphertext)
    except ProtectionKeyUnavailable:
        raise
    except Exception as exc:
        raise ProtectionKeyUnavailable() from exc


def decrypt_api_key(
    encrypted_api_key: bytes,
    *,
    user_id: UUID,
    capability: Capability,
    key_provider: ProtectionKeyProvider,
) -> str:
    """Decrypt an API Key or report an internal failure without exposing details."""

    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        if not encrypted_api_key.startswith(b"v1:"):
            raise ValueError("unsupported secret format")
        raw = base64.urlsafe_b64decode(encrypted_api_key[3:])
        plaintext = AESGCM(_cipher_key(key_provider.get_key())).decrypt(
            raw[:12],
            raw[12:],
            _aad(user_id, capability),
        )
        value = plaintext.decode("utf-8")
        if not value:
            raise ValueError("empty secret")
        return value
    except ProtectionKeyUnavailable:
        raise
    except Exception as exc:
        raise SecretDecryptionFailed() from exc


class AIServiceConfigInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_type: str = Field(min_length=1, max_length=100)
    endpoint: str = Field(min_length=1, max_length=2048)
    api_key: str | None = Field(default=None, max_length=4096)
    model: str | None = Field(default=None, max_length=255)
    dimension: int | None = Field(default=None, gt=0)
    timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    max_retries: int = Field(default=2, ge=0, le=3)
    status: Literal["available", "unavailable"] | None = None
    failure_category: FailureCategory | None = None

    @field_validator("service_type", "endpoint", "model", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("api_key")
    @classmethod
    def reject_empty_api_key(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("API Key cannot be empty")
        return value


@dataclass(frozen=True)
class AIServiceConfigRecord:
    id: UUID
    user_id: UUID
    capability: Capability
    service_type: str
    endpoint: str
    model: str | None
    dimension: int | None
    timeout_seconds: float
    max_retries: int
    encrypted_api_key: bytes
    status: str
    failure_category: str | None
    created_at: datetime
    updated_at: datetime


def _user_uuid(user_id: UUID | str) -> UUID:
    return user_id if isinstance(user_id, UUID) else UUID(str(user_id))


def _validate_input(
    capability: Capability,
    payload: AIServiceConfigInput,
    *,
    require_api_key: bool,
) -> None:
    if require_api_key and (payload.api_key is None or not payload.api_key.strip()):
        raise APIKeyRequired()
    parsed = urlparse(payload.endpoint)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.hostname is None
        or parsed.username
        or parsed.password
        or parsed.fragment
        or any(character.isspace() for character in payload.endpoint)
    ):
        raise InvalidAIConfig()
    if capability in {"embedding", "llm"} and not payload.model:
        raise InvalidAIConfig()
    if capability == "embedding" and payload.dimension is None:
        raise InvalidAIConfig()
    if payload.status != "unavailable" and payload.failure_category is not None:
        raise InvalidAIConfig()
    if payload.status == "unavailable" and payload.failure_category is None:
        raise InvalidAIConfig()


def _public_config(record: AIServiceConfigRecord, *, has_api_key: bool) -> dict[str, object]:
    return {
        "id": str(record.id),
        "capability": record.capability,
        "service_type": record.service_type,
        "endpoint": record.endpoint,
        "model": record.model,
        "dimension": record.dimension,
        "timeout_seconds": record.timeout_seconds,
        "max_retries": record.max_retries,
        "status": record.status,
        "failure_category": record.failure_category,
        "has_api_key": has_api_key,
        "api_key_masked": MASKED_API_KEY if has_api_key else None,
        "requires_reentry": not has_api_key,
        "recovery_direction": (
            "重新录入 API Key" if not has_api_key else _recovery_direction(record.failure_category)
        ),
        "created_at": record.created_at.isoformat(),
        "updated_at": record.updated_at.isoformat(),
}


def _recovery_direction(category: str | None) -> str | None:
    directions = {
        "authentication": "检查 API Key 和服务权限后重新测试",
        "quota": "检查服务额度或账单状态后重新测试",
        "connection": "检查服务地址和网络连接后重新测试",
        "network_timeout": "检查网络连接或服务超时设置后重新测试",
        "invalid_parameters": "检查模型、请求参数和能力配置后重新测试",
        "incompatible_response": "检查服务类型、适配器和返回格式是否匹配",
        "dimension_mismatch": "将 Embedding 维度调整为服务实际维度后重新测试",
        "configuration_protection": "重新录入 API Key 以恢复配置保护",
        "not_configured": "填写服务类型、地址和必要凭据后重新测试",
        "unavailable": "检查服务配置和运行状态后重新测试",
    }
    return directions.get(category)


def _next_status(
    existing: AIServiceConfigRecord | None,
    payload: AIServiceConfigInput,
    *,
    default_status: str = "available",
) -> str:
    if payload.status is not None:
        return payload.status
    return existing.status if existing is not None else default_status


def _next_failure_category(
    existing: AIServiceConfigRecord | None,
    payload: AIServiceConfigInput,
) -> str | None:
    if payload.status is not None:
        return payload.failure_category
    return existing.failure_category if existing is not None else None


def _redacted_config(record: AIServiceConfigRecord) -> dict[str, object]:
    return {
        key: value
        for key, value in _public_config(record, has_api_key=False).items()
        if key not in {"api_key_masked", "has_api_key"}
    }


class AIConfigStore(Protocol):
    def list_for_user(self, user_id: UUID | str) -> list[dict[str, object]]: ...

    def get_public(self, user_id: UUID | str, capability: Capability) -> dict[str, object]: ...

    def upsert(
        self,
        user_id: UUID | str,
        capability: Capability,
        payload: AIServiceConfigInput,
    ) -> dict[str, object]: ...

    def delete(self, user_id: UUID | str, capability: Capability) -> None: ...

    def get_service_config(
        self, user_id: UUID | str, capability: Capability
    ) -> ServiceConfig | None: ...

    def get_service_config_for_connection_test(
        self, user_id: UUID | str, capability: Capability
    ) -> ServiceConfig | None: ...

    def summarize_for_admin(self) -> list[dict[str, object]]: ...


class _ProtectedConfigMixin:
    def _available_public(self, record: AIServiceConfigRecord) -> dict[str, object]:
        self._mark_available(record)
        available = AIServiceConfigRecord(
            **{
                **record.__dict__,
                "status": "available",
                "failure_category": None,
            }
        )
        return _public_config(available, has_api_key=True)

    def _unavailable_public(self, record: AIServiceConfigRecord) -> dict[str, object]:
        self._mark_unavailable(record)
        unavailable = AIServiceConfigRecord(
            **{
                **record.__dict__,
                "status": "unavailable",
                "failure_category": "configuration_protection",
            }
        )
        return _public_config(unavailable, has_api_key=False)

    def _public(self, record: AIServiceConfigRecord) -> dict[str, object]:
        try:
            decrypt_api_key(
                record.encrypted_api_key,
                user_id=record.user_id,
                capability=record.capability,
                key_provider=self._key_provider,
            )
        except ProtectionKeyUnavailable:
            return self._unavailable_public(record)
        except SecretDecryptionFailed:
            return self._unavailable_public(record)
        if (
            record.status == "unavailable"
            and record.failure_category == "configuration_protection"
        ):
            return self._available_public(record)
        return _public_config(record, has_api_key=True)

    def _runtime_config(
        self,
        record: AIServiceConfigRecord,
        *,
        allow_unavailable: bool = False,
    ) -> ServiceConfig | None:
        test_runtime = getattr(getattr(self, "_settings", None), "app_env", None) == "test"
        if not allow_unavailable and (
            record.status != "available"
            and record.failure_category != "configuration_protection"
            and not test_runtime
        ):
            return None
        try:
            api_key = decrypt_api_key(
                record.encrypted_api_key,
                user_id=record.user_id,
                capability=record.capability,
                key_provider=self._key_provider,
            )
        except ProtectionKeyUnavailable:
            self._mark_unavailable(record)
            return None
        except SecretDecryptionFailed:
            self._mark_unavailable(record)
            return None
        if (
            record.status == "unavailable"
            and record.failure_category == "configuration_protection"
        ):
            self._mark_available(record)
        return ServiceConfig(
            capability=record.capability,
            service_type=record.service_type,
            endpoint=record.endpoint,
            api_key=api_key,
            model=record.model,
            dimension=record.dimension,
            timeout_seconds=record.timeout_seconds,
            max_retries=record.max_retries,
        )


class InMemoryAIConfigStore(_ProtectedConfigMixin):
    """Deterministic API-level store used by tests and local contract fixtures."""

    def __init__(
        self,
        settings: Settings,
        *,
        key_provider: ProtectionKeyProvider | None = None,
    ) -> None:
        self._settings = settings
        self._key_provider = key_provider or (
            EphemeralTestProtectionKeyProvider()
            if settings.app_env == "test"
            else DefaultProtectionKeyProvider(settings)
        )
        self._lock = RLock()
        self._records: dict[tuple[UUID, Capability], AIServiceConfigRecord] = {}

    def _mark_unavailable(self, record: AIServiceConfigRecord) -> None:
        with self._lock:
            current = self._records.get((record.user_id, record.capability))
            if current is not None:
                self._records[(record.user_id, record.capability)] = AIServiceConfigRecord(
                    **{
                        **current.__dict__,
                        "status": "unavailable",
                        "failure_category": "configuration_protection",
                    }
                )

    def _mark_available(self, record: AIServiceConfigRecord) -> None:
        with self._lock:
            current = self._records.get((record.user_id, record.capability))
            if current is not None:
                self._records[(record.user_id, record.capability)] = AIServiceConfigRecord(
                    **{
                        **current.__dict__,
                        "status": "available",
                        "failure_category": None,
                    }
                )

    def has_service_config(self, user_id: UUID | str, capability: Capability) -> bool:
        with self._lock:
            return self._get_record(user_id, capability) is not None

    def _get_record(
        self, user_id: UUID | str, capability: Capability
    ) -> AIServiceConfigRecord | None:
        return self._records.get((_user_uuid(user_id), capability))

    def list_for_user(self, user_id: UUID | str) -> list[dict[str, object]]:
        owner_id = _user_uuid(user_id)
        with self._lock:
            records = [
                record
                for (record_owner, _), record in self._records.items()
                if record_owner == owner_id
            ]
        return [
            self._public(record) for record in sorted(records, key=lambda item: item.capability)
        ]

    def get_public(self, user_id: UUID | str, capability: Capability) -> dict[str, object]:
        with self._lock:
            record = self._get_record(user_id, capability)
        if record is None:
            raise AIConfigNotFound()
        return self._public(record)

    def upsert(
        self,
        user_id: UUID | str,
        capability: Capability,
        payload: AIServiceConfigInput,
    ) -> dict[str, object]:
        owner_id = _user_uuid(user_id)
        with self._lock:
            existing = self._get_record(owner_id, capability)
            _validate_input(capability, payload, require_api_key=existing is None)
            now = datetime.now(UTC)
            encrypted = (
                encrypt_api_key(
                    payload.api_key or "",
                    user_id=owner_id,
                    capability=capability,
                    key_provider=self._key_provider,
                )
                if payload.api_key is not None
                else existing.encrypted_api_key
            )
            record = AIServiceConfigRecord(
                id=existing.id if existing else uuid4(),
                user_id=owner_id,
                capability=capability,
                service_type=payload.service_type,
                endpoint=payload.endpoint,
                model=payload.model,
                dimension=payload.dimension,
                timeout_seconds=payload.timeout_seconds,
                max_retries=payload.max_retries,
                encrypted_api_key=encrypted,
                status=_next_status(
                    existing,
                    payload,
                    default_status=(
                        "available"
                        if self._settings.ai_runtime_mode == "offline_test"
                        else "unavailable"
                    ),
                ),
                failure_category=_next_failure_category(existing, payload),
                created_at=existing.created_at if existing else now,
                updated_at=now,
            )
            self._records[(owner_id, capability)] = record
        return self._public(record)

    def delete(self, user_id: UUID | str, capability: Capability) -> None:
        owner_id = _user_uuid(user_id)
        with self._lock:
            if self._records.pop((owner_id, capability), None) is None:
                raise AIConfigNotFound()

    def get_service_config(
        self, user_id: UUID | str, capability: Capability
    ) -> ServiceConfig | None:
        with self._lock:
            record = self._get_record(user_id, capability)
        return None if record is None else self._runtime_config(record)

    def get_service_config_for_connection_test(
        self, user_id: UUID | str, capability: Capability
    ) -> ServiceConfig | None:
        with self._lock:
            record = self._get_record(user_id, capability)
        return (
            None
            if record is None
            else self._runtime_config(record, allow_unavailable=True)
        )

    def export_redacted(self, user_id: UUID | str | None = None) -> dict[str, object]:
        owners = {_user_uuid(user_id)} if user_id is not None else None
        with self._lock:
            records = [
                record
                for record in self._records.values()
                if owners is None or record.user_id in owners
            ]
        return {
            "items": [_redacted_config(record) for record in records]
        }

    def summarize_for_admin(self) -> list[dict[str, object]]:
        with self._lock:
            records = list(self._records.values())
        summary: list[dict[str, object]] = []
        for capability in CAPABILITIES:
            capability_records = [item for item in records if item.capability == capability]
            available = sum(item.status == "available" for item in capability_records)
            summary.append(
                {
                    "capability": capability,
                    "configured_count": len(capability_records),
                    "available_count": available,
                    "unavailable_count": len(capability_records) - available,
                }
            )
        return summary

    def corrupt_secret_for_test(self, user_id: UUID | str, capability: Capability) -> None:
        owner_id = _user_uuid(user_id)
        with self._lock:
            record = self._records[(owner_id, capability)]
            self._records[(owner_id, capability)] = AIServiceConfigRecord(
                **{**record.__dict__, "encrypted_api_key": b"corrupted"}
            )


class PostgresAIConfigStore(_ProtectedConfigMixin):
    """PostgreSQL-backed store; only encrypted API-key bytes reach the database."""

    def __init__(
        self, settings: Settings, *, key_provider: ProtectionKeyProvider | None = None
    ) -> None:
        self._settings = settings
        self._key_provider = key_provider or DefaultProtectionKeyProvider(settings)

    def _connect(self):
        try:
            import psycopg
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("database driver is unavailable") from exc
        return psycopg.connect(
            self._settings.database_url,
            connect_timeout=int(self._settings.db_connect_timeout_seconds),
        )

    @staticmethod
    def _record(row: tuple[object, ...]) -> AIServiceConfigRecord:
        return AIServiceConfigRecord(
            id=UUID(str(row[0])),
            user_id=UUID(str(row[1])),
            capability=str(row[2]),  # type: ignore[arg-type]
            service_type=str(row[3]),
            endpoint=str(row[4]),
            model=None if row[5] is None else str(row[5]),
            dimension=None if row[6] is None else int(row[6]),
            timeout_seconds=float(row[7]),
            max_retries=int(row[8]),
            encrypted_api_key=bytes(row[9]),
            status=str(row[10]),
            failure_category=None if row[11] is None else str(row[11]),
            created_at=row[12],
            updated_at=row[13],
        )

    def _fetch_one(self, user_id: UUID, capability: Capability):
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, user_id, capability, service_type, endpoint, model,
                           dimension, timeout_seconds, max_retries, encrypted_api_key,
                           status, failure_category, created_at, updated_at
                    FROM app_ai_service_configs
                    WHERE user_id = %s AND capability = %s
                    """,
                    (user_id, capability),
                )
                row = cursor.fetchone()
        return None if row is None else self._record(row)

    def _mark_unavailable(self, record: AIServiceConfigRecord) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE app_ai_service_configs
                    SET status = 'unavailable',
                        failure_category = 'configuration_protection',
                        updated_at = now()
                    WHERE user_id = %s AND capability = %s
                    """,
                    (record.user_id, record.capability),
                )

    def _mark_available(self, record: AIServiceConfigRecord) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE app_ai_service_configs
                    SET status = 'available',
                        failure_category = NULL,
                        updated_at = now()
                    WHERE user_id = %s AND capability = %s
                    """,
                    (record.user_id, record.capability),
                )

    def has_service_config(self, user_id: UUID | str, capability: Capability) -> bool:
        return self._fetch_one(_user_uuid(user_id), capability) is not None

    def list_for_user(self, user_id: UUID | str) -> list[dict[str, object]]:
        owner_id = _user_uuid(user_id)
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, user_id, capability, service_type, endpoint, model,
                           dimension, timeout_seconds, max_retries, encrypted_api_key,
                           status, failure_category, created_at, updated_at
                    FROM app_ai_service_configs WHERE user_id = %s ORDER BY capability
                    """,
                    (owner_id,),
                )
                records = [self._record(row) for row in cursor.fetchall()]
        return [self._public(record) for record in records]

    def get_public(self, user_id: UUID | str, capability: Capability) -> dict[str, object]:
        record = self._fetch_one(_user_uuid(user_id), capability)
        if record is None:
            raise AIConfigNotFound()
        return self._public(record)

    def upsert(
        self,
        user_id: UUID | str,
        capability: Capability,
        payload: AIServiceConfigInput,
    ) -> dict[str, object]:
        owner_id = _user_uuid(user_id)
        existing = self._fetch_one(owner_id, capability)
        _validate_input(capability, payload, require_api_key=existing is None)
        encrypted = (
            encrypt_api_key(
                payload.api_key or "",
                user_id=owner_id,
                capability=capability,
                key_provider=self._key_provider,
            )
            if payload.api_key is not None
            else existing.encrypted_api_key
        )
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO app_ai_service_configs
                        (id, user_id, capability, service_type, endpoint, model, dimension,
                         timeout_seconds, max_retries, encrypted_api_key, status, failure_category)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (user_id, capability) DO UPDATE SET
                        service_type = EXCLUDED.service_type,
                        endpoint = EXCLUDED.endpoint,
                        model = EXCLUDED.model,
                        dimension = EXCLUDED.dimension,
                        timeout_seconds = EXCLUDED.timeout_seconds,
                        max_retries = EXCLUDED.max_retries,
                        encrypted_api_key = EXCLUDED.encrypted_api_key,
                        status = EXCLUDED.status,
                        failure_category = EXCLUDED.failure_category,
                        updated_at = now()
                    RETURNING id, user_id, capability, service_type, endpoint, model,
                              dimension, timeout_seconds, max_retries, encrypted_api_key,
                              status, failure_category, created_at, updated_at
                    """,
                    (
                        existing.id if existing else uuid4(),
                        owner_id,
                        capability,
                        payload.service_type,
                        payload.endpoint,
                        payload.model,
                        payload.dimension,
                        payload.timeout_seconds,
                        payload.max_retries,
                        encrypted,
                        _next_status(
                            existing,
                            payload,
                            default_status=(
                                "available"
                                if self._settings.ai_runtime_mode == "offline_test"
                                else "unavailable"
                            ),
                        ),
                        _next_failure_category(existing, payload),
                    ),
                )
                record = self._record(cursor.fetchone())
        return self._public(record)

    def delete(self, user_id: UUID | str, capability: Capability) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    DELETE FROM app_ai_service_configs
                    WHERE user_id = %s AND capability = %s
                    RETURNING id
                    """,
                    (_user_uuid(user_id), capability),
                )
                if cursor.fetchone() is None:
                    raise AIConfigNotFound()

    def get_service_config(
        self, user_id: UUID | str, capability: Capability
    ) -> ServiceConfig | None:
        record = self._fetch_one(_user_uuid(user_id), capability)
        return None if record is None else self._runtime_config(record)

    def get_service_config_for_connection_test(
        self, user_id: UUID | str, capability: Capability
    ) -> ServiceConfig | None:
        record = self._fetch_one(_user_uuid(user_id), capability)
        return (
            None
            if record is None
            else self._runtime_config(record, allow_unavailable=True)
        )

    def export_redacted(self, user_id: UUID | str | None = None) -> dict[str, object]:
        if user_id is not None:
            owner_id = _user_uuid(user_id)
            with self._connect() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT id, user_id, capability, service_type, endpoint, model,
                               dimension, timeout_seconds, max_retries, encrypted_api_key,
                               status, failure_category, created_at, updated_at
                        FROM app_ai_service_configs WHERE user_id = %s ORDER BY capability
                        """,
                        (owner_id,),
                    )
                    records = [self._record(row) for row in cursor.fetchall()]
            return {"items": [_redacted_config(record) for record in records]}
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, user_id, capability, service_type, endpoint, model,
                           dimension, timeout_seconds, max_retries, encrypted_api_key,
                           status, failure_category, created_at, updated_at
                    FROM app_ai_service_configs ORDER BY user_id, capability
                    """
                )
                records = [self._record(row) for row in cursor.fetchall()]
        return {"items": [_redacted_config(record) for record in records]}

    def summarize_for_admin(self) -> list[dict[str, object]]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT capability,
                           COUNT(*) AS configured_count,
                           COUNT(*) FILTER (WHERE status = 'available') AS available_count,
                           COUNT(*) FILTER (WHERE status = 'unavailable') AS unavailable_count
                    FROM app_ai_service_configs
                    GROUP BY capability
                    """
                )
                rows = cursor.fetchall()
        by_capability = {
            str(row[0]): {
                "capability": str(row[0]),
                "configured_count": int(row[1]),
                "available_count": int(row[2]),
                "unavailable_count": int(row[3]),
            }
            for row in rows
        }
        return [
            by_capability.get(
                capability,
                {
                    "capability": capability,
                    "configured_count": 0,
                    "available_count": 0,
                    "unavailable_count": 0,
                },
            )
            for capability in CAPABILITIES
        ]


def runtime_configs_for_user(
    store: AIConfigStore,
    user_id: UUID | str,
) -> dict[Capability, ServiceConfig]:
    """Build the decrypted runtime source for T03 without exposing it publicly."""

    configs: dict[Capability, ServiceConfig] = {}
    for capability in CAPABILITIES:
        config = store.get_service_config(user_id, capability)
        if config is not None:
            configs[capability] = config
    return configs
