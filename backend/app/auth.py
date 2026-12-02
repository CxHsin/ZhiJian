"""Authentication, account state, and session ownership primitives."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import RLock
from typing import Literal, Protocol
from uuid import UUID, uuid4

from fastapi import Header, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import Settings
from .errors import PublicApiError

UserRole = Literal["user", "admin"]
AccountStatus = Literal["active", "disabled"]
SESSION_TTL = timedelta(hours=12)
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DUMMY_PASSWORD_HASH = (
    "scrypt$16384$8$1$AAAAAAAAAAAAAAAAAAAAAA=="
    "$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=="
)


@dataclass(frozen=True)
class UserRecord:
    id: UUID
    email: str
    role: UserRole
    status: AccountStatus


@dataclass(frozen=True)
class AuthSession:
    user: UserRecord
    access_token: str
    expires_at: datetime


class AuthStore(Protocol):
    def register(self, email: str, password: str) -> AuthSession: ...

    def login(self, email: str, password: str) -> AuthSession: ...

    def resolve(self, access_token: str) -> UserRecord: ...

    def revoke(self, access_token: str) -> None: ...

    def set_status(self, user_id: UUID, status: AccountStatus) -> None: ...

    def account_dates(self, user_id: UUID) -> dict[str, object]: ...

    def list_users(self) -> list[UserRecord]: ...

    def revoke_user_sessions(self, user_id: UUID) -> None: ...

    def set_role(self, user_id: UUID, role: UserRole) -> None: ...


class AccountAlreadyExists(PublicApiError):
    def __init__(self) -> None:
        super().__init__(409, "ACCOUNT_ALREADY_EXISTS", "an account with this email already exists")


class AccountNotFound(PublicApiError):
    def __init__(self) -> None:
        super().__init__(404, "ACCOUNT_NOT_FOUND", "the requested account was not found")


class AccountDisabled(PublicApiError):
    def __init__(self) -> None:
        super().__init__(403, "ACCOUNT_DISABLED", "this account is disabled")


class InvalidCredentials(PublicApiError):
    def __init__(self) -> None:
        super().__init__(401, "INVALID_CREDENTIALS", "email or password is incorrect")


class AuthenticationRequired(PublicApiError):
    def __init__(self) -> None:
        super().__init__(401, "AUTHENTICATION_REQUIRED", "authentication is required")


class SessionInvalid(PublicApiError):
    def __init__(self) -> None:
        super().__init__(401, "INVALID_SESSION", "the authentication session is invalid or expired")


class AdminRequired(PublicApiError):
    def __init__(self) -> None:
        super().__init__(403, "ADMIN_REQUIRED", "administrator access is required")


class AdminContentAccessDenied(PublicApiError):
    def __init__(self) -> None:
        super().__init__(
            403, "ADMIN_CONTENT_ACCESS_DENIED", "administrators cannot access user content"
        )


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not _EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("a valid email is required")
        return normalized


def _now() -> datetime:
    return datetime.now(UTC)


def _normalize_email(email: str) -> str:
    return email.strip().casefold()


def hash_password(password: str) -> str:
    """Hash a password with a salted, memory-hard scrypt record."""

    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=64,
    )
    salt_value = base64.urlsafe_b64encode(salt).decode("ascii")
    digest_value = base64.urlsafe_b64encode(digest).decode("ascii")
    return f"scrypt$16384$8$1${salt_value}${digest_value}"


def verify_password(password: str, encoded: str) -> bool:
    """Verify a password without making the stored hash or password observable."""

    try:
        algorithm, n, r, p, salt_value, digest_value = encoded.split("$", 5)
        if algorithm != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_value.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_value.encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except (ValueError, TypeError, UnicodeError):
        return False
    return hmac.compare_digest(actual, expected)


def _token_hash(access_token: str) -> str:
    return hashlib.sha256(access_token.encode("ascii")).hexdigest()


def _new_token() -> str:
    return secrets.token_urlsafe(32)


def public_user(user: UserRecord) -> dict[str, str]:
    return {
        "id": str(user.id),
        "email": user.email,
        "role": user.role,
        "status": user.status,
    }


def auth_response(session: AuthSession) -> dict[str, object]:
    return {
        "user": public_user(session.user),
        "access_token": session.access_token,
        "token_type": "bearer",
        "expires_in": max(0, int((session.expires_at - _now()).total_seconds())),
    }


def extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise AuthenticationRequired()
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.casefold() != "bearer" or not token.strip():
        raise AuthenticationRequired()
    return token.strip()


def current_user(
    request: Request,
    authorization: str | None = Header(default=None),
) -> UserRecord:
    """Reusable FastAPI dependency for all user-owned product operations."""

    user = request.app.state.auth_store.resolve(extract_bearer_token(authorization))
    if user.role == "admin":
        raise AdminContentAccessDenied()
    return user


def current_principal(
    request: Request,
    authorization: str | None = Header(default=None),
) -> UserRecord:
    """Resolve an authenticated identity for shared and administrative endpoints."""

    return request.app.state.auth_store.resolve(extract_bearer_token(authorization))


def require_admin(
    request: Request,
    authorization: str | None = Header(default=None),
) -> UserRecord:
    user = current_principal(request, authorization)
    if user.role != "admin":
        raise AdminRequired()
    return user


@dataclass
class _MemorySession:
    user_id: UUID
    expires_at: datetime
    revoked: bool = False


class InMemoryAuthStore:
    """Deterministic test store with the same ownership checks as production storage."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._users_by_email: dict[str, tuple[UserRecord, str]] = {}
        self._users_by_id: dict[UUID, tuple[UserRecord, str]] = {}
        self._sessions: dict[str, _MemorySession] = {}

    def _issue_session(self, user: UserRecord) -> AuthSession:
        access_token = _new_token()
        expires_at = _now() + SESSION_TTL
        self._sessions[_token_hash(access_token)] = _MemorySession(user.id, expires_at)
        return AuthSession(user, access_token, expires_at)

    def register(self, email: str, password: str) -> AuthSession:
        normalized = _normalize_email(email)
        password_hash = hash_password(password)
        with self._lock:
            if normalized in self._users_by_email:
                raise AccountAlreadyExists()
            user = UserRecord(uuid4(), normalized, "user", "active")
            self._users_by_email[normalized] = (user, password_hash)
            self._users_by_id[user.id] = (user, password_hash)
            return self._issue_session(user)

    def login(self, email: str, password: str) -> AuthSession:
        normalized = _normalize_email(email)
        with self._lock:
            stored = self._users_by_email.get(normalized)
            if stored is None:
                verify_password(password, _DUMMY_PASSWORD_HASH)
                raise InvalidCredentials()
            user, password_hash = stored
            if not verify_password(password, password_hash):
                raise InvalidCredentials()
            if user.status == "disabled":
                raise AccountDisabled()
            return self._issue_session(user)

    def resolve(self, access_token: str) -> UserRecord:
        with self._lock:
            session = self._sessions.get(_token_hash(access_token))
            if session is None or session.revoked or session.expires_at <= _now():
                raise SessionInvalid()
            stored = self._users_by_id.get(session.user_id)
            if stored is None:
                raise SessionInvalid()
            user = stored[0]
            if user.status == "disabled":
                raise AccountDisabled()
            return user

    def revoke(self, access_token: str) -> None:
        with self._lock:
            session = self._sessions.get(_token_hash(access_token))
            if session is None or session.revoked or session.expires_at <= _now():
                raise SessionInvalid()
            session.revoked = True

    def set_status(self, user_id: UUID, status: AccountStatus) -> None:
        with self._lock:
            stored = self._users_by_id.get(user_id)
            if stored is None:
                raise AccountNotFound()
            old_user, password_hash = stored
            user = UserRecord(old_user.id, old_user.email, old_user.role, status)
            self._users_by_id[user.id] = (user, password_hash)
            self._users_by_email[user.email] = (user, password_hash)

    def account_dates(self, user_id: UUID) -> dict[str, object]:
        return {"created_at": None, "last_login_at": None}

    def list_users(self) -> list[UserRecord]:
        with self._lock:
            return sorted(
                (stored[0] for stored in self._users_by_id.values()),
                key=lambda user: (user.email, str(user.id)),
            )

    def revoke_user_sessions(self, user_id: UUID) -> None:
        with self._lock:
            if user_id not in self._users_by_id:
                raise AccountNotFound()
            for session in self._sessions.values():
                if session.user_id == user_id:
                    session.revoked = True

    def set_role(self, user_id: UUID, role: UserRole) -> None:
        with self._lock:
            stored = self._users_by_id.get(user_id)
            if stored is None:
                raise AccountNotFound()
            old_user, password_hash = stored
            user = UserRecord(old_user.id, old_user.email, role, old_user.status)
            self._users_by_id[user.id] = (user, password_hash)
            self._users_by_email[user.email] = (user, password_hash)


class PostgresAuthStore:
    """PostgreSQL-backed auth store; sessions persist but only token hashes are stored."""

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
    def _user(row: tuple[object, ...]) -> UserRecord:
        return UserRecord(UUID(str(row[0])), str(row[1]), str(row[2]), str(row[3]))  # type: ignore[arg-type]

    def _issue_session(self, connection, user: UserRecord) -> AuthSession:
        access_token = _new_token()
        expires_at = _now() + SESSION_TTL
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO app_sessions (id, token_hash, user_id, expires_at)
                VALUES (%s, %s, %s, %s)
                """,
                (uuid4(), _token_hash(access_token), user.id, expires_at),
            )
        return AuthSession(user, access_token, expires_at)

    def register(self, email: str, password: str) -> AuthSession:
        normalized = _normalize_email(email)
        password_hash = hash_password(password)
        try:
            with self._connect() as connection:
                user_id = uuid4()
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO app_users (id, email, password_hash)
                        VALUES (%s, %s, %s)
                        RETURNING id, email, role, status
                        """,
                        (user_id, normalized, password_hash),
                    )
                    user = self._user(cursor.fetchone())
                return self._issue_session(connection, user)
        except Exception as exc:
            if exc.__class__.__name__ == "UniqueViolation":
                raise AccountAlreadyExists() from exc
            raise

    def login(self, email: str, password: str) -> AuthSession:
        normalized = _normalize_email(email)
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT id, email, role, status, password_hash FROM app_users WHERE email = %s",
                    (normalized,),
                )
                row = cursor.fetchone()
            if row is None:
                verify_password(password, _DUMMY_PASSWORD_HASH)
                raise InvalidCredentials()
            user = self._user(row)
            if not verify_password(password, str(row[4])):
                raise InvalidCredentials()
            if user.status == "disabled":
                raise AccountDisabled()
            return self._issue_session(connection, user)

    def resolve(self, access_token: str) -> UserRecord:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT u.id, u.email, u.role, u.status, s.expires_at, s.revoked_at
                    FROM app_sessions AS s
                    JOIN app_users AS u ON u.id = s.user_id
                    WHERE s.token_hash = %s
                    """,
                    (_token_hash(access_token),),
                )
                row = cursor.fetchone()
            if row is None or row[5] is not None or row[4] <= _now():
                raise SessionInvalid()
            user = self._user(row)
            if user.status == "disabled":
                raise AccountDisabled()
            return user

    def revoke(self, access_token: str) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE app_sessions
                    SET revoked_at = now()
                    WHERE token_hash = %s AND revoked_at IS NULL AND expires_at > now()
                    RETURNING id
                    """,
                    (_token_hash(access_token),),
                )
                if cursor.fetchone() is None:
                    raise SessionInvalid()

    def set_status(self, user_id: UUID, status: AccountStatus) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE app_users SET status = %s WHERE id = %s RETURNING id",
                    (status, user_id),
                )
                if cursor.fetchone() is None:
                    raise AccountNotFound()

    def account_dates(self, user_id: UUID) -> dict[str, object]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """SELECT created_at,
                        (SELECT max(created_at) FROM app_sessions WHERE user_id = app_users.id)
                        FROM app_users WHERE id = %s""",
                    (user_id,),
                )
                row = cursor.fetchone()
        if row is None:
            raise AccountNotFound()
        return {"created_at": row[0], "last_login_at": row[1]}

    def list_users(self) -> list[UserRecord]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT id, email, role, status FROM app_users ORDER BY email, id")
                rows = cursor.fetchall()
        return [self._user(row) for row in rows]

    def revoke_user_sessions(self, user_id: UUID) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE app_sessions SET revoked_at = now()
                    WHERE user_id = %s AND revoked_at IS NULL
                    RETURNING id
                    """,
                    (user_id,),
                )
                if cursor.rowcount == 0:
                    cursor.execute("SELECT id FROM app_users WHERE id = %s", (user_id,))
                    if cursor.fetchone() is None:
                        raise AccountNotFound()

    def set_role(self, user_id: UUID, role: UserRole) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE app_users SET role = %s WHERE id = %s RETURNING id",
                    (role, user_id),
                )
                if cursor.fetchone() is None:
                    raise AccountNotFound()
