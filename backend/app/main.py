"""FastAPI application factory for the Wayfinder API."""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Callable, Mapping
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Any
from uuid import UUID

from fastapi import Depends, FastAPI, File, Header, Query, Request, UploadFile, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse

from .ai import (
    AIAdapter,
    AIResult,
    Capability,
    OfflineResponses,
    RealServiceConfigs,
    ServiceConfig,
    build_adapters,
    build_adapters_for_user,
    describe_ai_runtime,
    describe_ai_service_adapters,
    public_ai_result,
    safe_failure,
    validate_service_config,
)
from .audit import AuditEvent, AuditOutcome, AuditStore, InMemoryAuditStore, PostgresAuditStore
from .auth import (
    AuthStore,
    Credentials,
    InMemoryAuthStore,
    PostgresAuthStore,
    UserRecord,
    auth_response,
    current_principal,
    current_user,
    extract_bearer_token,
    public_user,
    require_admin,
)
from .config import Settings, get_settings
from .conversations import (
    InMemoryNoteSearchSessionStore,
    NoteSearchMessage,
    NoteSearchQuestionInput,
    NoteSearchSession,
    NoteSearchSessionInput,
    NoteSearchSessionStore,
    PostgresNoteSearchSessionStore,
)
from .drafts import (
    DraftEditInput,
    DraftNotFound,
    DraftStore,
    FileImageStorage,
    FormalizeInput,
    ImageStorage,
    InMemoryDraftStore,
    InMemoryImageStorage,
    InvalidDraftTransition,
    NoteDraft,
    PostgresDraftStore,
    validate_uploaded_image,
)
from .errors import PublicApiError, StartupDependencyError
from .indexing import (
    InMemorySemanticIndexStore,
    PostgresSemanticIndexStore,
    SemanticIndex,
    SemanticIndexRetryNotAllowed,
    SemanticIndexStore,
    SemanticIndexWorker,
    embedding_vector_from_result,
)
from .migrations import check_database
from .notes import (
    FormalNote,
    InMemoryNoteStore,
    NoteInput,
    NoteNotFound,
    NoteStore,
    PostgresNoteStore,
    StoredNoteInput,
)
from .observability import (
    PostgresRuntimeMetrics,
    RuntimeMetrics,
    RuntimeMetricsSink,
    elapsed_milliseconds,
)
from .organization import (
    Category,
    CategoryNotFound,
    CategoryStore,
    InMemoryOrganizationStore,
    OrganizationNameInput,
    PostgresOrganizationStore,
    Tag,
    TagNotFound,
    TagStore,
)
from .ownership import OwnedResourceInput, OwnedResourceStore, require_owned_resource
from .runtime import initialize_runtime_dependencies
from .search import (
    KeywordSearchResult,
    NoteSearchResult,
    SearchOutcome,
    evidence_snippet,
    hybrid_search_notes,
    search_notes,
)
from .service_config import (
    AIConfigStore,
    AIServiceConfigInput,
    InMemoryAIConfigStore,
    PostgresAIConfigStore,
    ProtectionKeyProvider,
)
from .storage import check_storage

ReadinessProbe = Callable[[Settings], dict[str, object]]
logger = logging.getLogger(__name__)


def _connection_test_request(capability: Capability) -> dict[str, object]:
    """Use small, non-user data probes for configuration validation."""

    if capability == "ocr":
        return {
            "image": (
                "data:image/png;base64,"
                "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"
            )
        }
    if capability == "embedding":
        return {"text": "Wayfinder connection test"}
    return {
        "question": "What is this connection test?",
        "evidence": [{"title": "Connection test", "snippet": "This is a connectivity probe."}],
    }


def _readiness_snapshot(settings: Settings) -> dict[str, object]:
    database = check_database(settings)
    storage = check_storage(settings)
    checks = {
        "postgres": database,
        "pgvector": {
            "status": "ok" if database.get("pgvector_version") else "error",
            **(
                {"version": database["pgvector_version"]}
                if database.get("pgvector_version")
                else {}
            ),
        },
        "migrations": {
            "status": "ok" if database.get("migrations") == "applied" else "error",
            **(
                {"version": database["migration_version"]}
                if database.get("migration_version")
                else {}
            ),
        },
        "storage": storage,
    }
    ready = all(check.get("status") == "ok" for check in checks.values())
    return {"status": "ready" if ready else "not_ready", "checks": checks}


def create_app(
    settings: Settings | None = None,
    *,
    readiness_probe: ReadinessProbe | None = None,
    offline_responses: OfflineResponses | None = None,
    real_services: RealServiceConfigs | None = None,
    real_adapters: Mapping[Capability, AIAdapter] | None = None,
    auth_store: AuthStore | None = None,
    note_store: NoteStore | None = None,
    category_store: CategoryStore | None = None,
    tag_store: TagStore | None = None,
    draft_store: DraftStore | None = None,
    image_storage: ImageStorage | None = None,
    owned_resource_store: OwnedResourceStore | None = None,
    ai_config_store: AIConfigStore | None = None,
    protection_key_provider: ProtectionKeyProvider | None = None,
    semantic_index_store: SemanticIndexStore | None = None,
    note_search_session_store: NoteSearchSessionStore | None = None,
    audit_store: AuditStore | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            initialize_runtime_dependencies(settings)
        except StartupDependencyError as exc:
            logging.getLogger(__name__).critical("Startup dependency check failed: %s", exc)
            raise RuntimeError(str(exc)) from exc
        app.state.settings = settings
        yield

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Wayfinder public API foundation",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.readiness_probe = readiness_probe
    app.state.auth_store = auth_store or (
        InMemoryAuthStore() if settings.app_env == "test" else PostgresAuthStore(settings)
    )
    app.state.note_store = note_store or (
        InMemoryNoteStore() if settings.app_env == "test" else PostgresNoteStore(settings)
    )
    organization = (
        InMemoryOrganizationStore()
        if settings.app_env == "test"
        else PostgresOrganizationStore(settings)
    )
    app.state.category_store = category_store or organization.categories
    app.state.tag_store = tag_store or organization.tags
    app.state.draft_store = draft_store or (
        InMemoryDraftStore() if settings.app_env == "test" else PostgresDraftStore(settings)
    )
    app.state.image_storage = image_storage or (
        InMemoryImageStorage() if settings.app_env == "test" else FileImageStorage(settings)
    )
    app.state.owned_resource_store = owned_resource_store or OwnedResourceStore()
    app.state.ai_config_store = ai_config_store or (
        InMemoryAIConfigStore(settings, key_provider=protection_key_provider)
        if settings.app_env == "test"
        else PostgresAIConfigStore(settings, key_provider=protection_key_provider)
    )
    app.state.ai_adapters = build_adapters(
        settings,
        offline_responses=offline_responses,
        real_services=real_services,
        real_adapters=real_adapters,
    )
    app.state.real_adapters = real_adapters or {}
    app.state.semantic_index_store = semantic_index_store or (
        InMemorySemanticIndexStore()
        if settings.app_env == "test"
        else PostgresSemanticIndexStore(settings)
    )
    app.state.note_search_session_store = note_search_session_store or (
        InMemoryNoteSearchSessionStore()
        if settings.app_env == "test"
        else PostgresNoteSearchSessionStore(settings)
    )
    app.state.audit_store = audit_store or (
        InMemoryAuditStore() if settings.app_env == "test" else PostgresAuditStore(settings)
    )
    app.state.audit_fallback_store = InMemoryAuditStore()
    app.state.runtime_metrics: RuntimeMetricsSink = (
        RuntimeMetrics() if settings.app_env == "test" else PostgresRuntimeMetrics(settings)
    )

    def record_audit(
        *,
        actor: UserRecord | None,
        action: str,
        object_id: UUID | str,
        outcome: AuditOutcome,
        metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Record safe operational events without making them a request dependency."""

        try:
            app.state.audit_store.record(
                actor=str(actor.id) if actor is not None else "anonymous",
                action=action,
                object_id=str(object_id),
                outcome=outcome,
                metadata=metadata,
            )
        except Exception:
            logger.warning("audit persistence is unavailable; verify audit database connectivity")
            try:
                app.state.audit_fallback_store.record(
                    actor=str(actor.id) if actor is not None else "anonymous",
                    action=action,
                    object_id=str(object_id),
                    outcome=outcome,
                    metadata=metadata,
                )
            except Exception:
                logger.warning("audit fallback recording is unavailable")

    def list_audit_events(limit: int) -> list[AuditEvent]:
        try:
            primary = app.state.audit_store.list_recent(limit)
        except Exception:
            logger.warning("audit retrieval is unavailable; verify audit database connectivity")
            primary = []
        try:
            fallback = app.state.audit_fallback_store.list_recent(limit)
        except Exception:
            logger.warning("audit fallback retrieval is unavailable")
            fallback = []
        if not fallback:
            return primary
        return sorted(
            [*primary, *fallback],
            key=lambda event: (event.occurred_at, str(event.id)),
            reverse=True,
        )[:limit]

    def record_ai_result(
        capability: Capability,
        result: AIResult,
        started: float,
        *,
        is_test: bool = False,
    ) -> None:
        try:
            app.state.runtime_metrics.record_ai(
                capability,
                succeeded=result.succeeded,
                elapsed_ms=elapsed_milliseconds(started),
                failure_category=result.failure.category if result.failure is not None else None,
                status="available" if result.succeeded else "unavailable",
                is_test=is_test,
            )
        except Exception:
            logger.warning("runtime AI metric recording is unavailable")

    def invoke_ai(
        capability: Capability,
        adapter: AIAdapter,
        request: Mapping[str, object],
        *,
        normalize: Callable[[AIResult], AIResult] | None = None,
        is_test: bool = False,
    ) -> AIResult:
        """Invoke one capability and retain only aggregate, safe runtime data."""

        started = perf_counter()
        try:
            result = adapter.invoke(request)
        except Exception:
            result = safe_failure(
                capability,
                "unavailable",
                deterministic=settings.ai_runtime_mode == "offline_test",
            )
        if not isinstance(result, AIResult):
            result = safe_failure(
                capability,
                "incompatible_response",
                deterministic=settings.ai_runtime_mode == "offline_test",
            )
        if normalize is not None:
            try:
                result = normalize(result)
            except Exception:
                result = safe_failure(
                    capability,
                    "incompatible_response",
                    deterministic=result.deterministic,
                )
        record_ai_result(capability, result, started, is_test=is_test)
        return result

    @app.middleware("http")
    async def collect_http_metrics(request: Request, call_next):
        started = perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            try:
                app.state.runtime_metrics.record_http(500, elapsed_milliseconds(started))
            except Exception:
                logger.warning("runtime HTTP metric recording is unavailable")
            raise
        try:
            app.state.runtime_metrics.record_http(
                response.status_code, elapsed_milliseconds(started)
            )
        except Exception:
            logger.warning("runtime HTTP metric recording is unavailable")
        return response

    def embedding_adapter_for_user(user_id: UUID):
        return build_adapters_for_user(
            settings,
            user_id,
            app.state.ai_config_store,
            offline_responses=offline_responses,
            real_adapters=real_adapters,
        )["embedding"]

    def embedding_config_for_user(user_id: UUID):
        return app.state.ai_config_store.get_service_config(user_id, "embedding")

    app.state.semantic_index_worker = SemanticIndexWorker(
        app.state.note_store,
        app.state.semantic_index_store,
        adapter_for_user=embedding_adapter_for_user,
        config_for_user=embedding_config_for_user,
        offline=settings.ai_runtime_mode == "offline_test",
        runtime_metrics=app.state.runtime_metrics,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(PublicApiError)
    async def public_api_error(_request: Request, exc: PublicApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_error(
        _request: Request,
        _exc: RequestValidationError,
    ) -> JSONResponse:
        # Validation details can echo untrusted input. Keep this boundary generic.
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "INVALID_REQUEST",
                    "message": "the request fields are invalid",
                }
            },
        )

    @app.get("/api/v1/health/live", tags=["health"])
    async def liveness() -> dict[str, str]:
        return {"status": "ok", "service": "api", "version": settings.app_version}

    @app.get("/api/v1/health/ready", tags=["health"])
    async def readiness() -> Any:
        probe = app.state.readiness_probe
        snapshot = probe(settings) if probe is not None else _readiness_snapshot(settings)
        if snapshot.get("status") == "ready":
            return {"status": "ready", "service": "api", "checks": snapshot["checks"]}
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "service": "api",
                "error": {
                    "code": "DEPENDENCY_UNAVAILABLE",
                    "message": "required runtime dependencies are unavailable",
                },
                "checks": snapshot.get("checks", {}),
            },
        )

    @app.get("/api/v1/system/runtime", tags=["system"])
    async def runtime() -> dict[str, object]:
        return {
            "service": "api",
            "api_version": "v1",
            "app_version": settings.app_version,
            **settings.public_summary(),
            "ai": describe_ai_runtime(settings),
        }

    @app.post("/api/v1/auth/register", tags=["auth"], status_code=status.HTTP_201_CREATED)
    async def register(credentials: Credentials) -> JSONResponse:
        session = app.state.auth_store.register(credentials.email, credentials.password)
        return JSONResponse(
            status_code=status.HTTP_201_CREATED,
            content=auth_response(session),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/v1/auth/login", tags=["auth"])
    async def login(credentials: Credentials) -> JSONResponse:
        try:
            session = app.state.auth_store.login(credentials.email, credentials.password)
        except PublicApiError as exc:
            record_audit(
                actor=None,
                action="auth.login",
                object_id="unknown",
                outcome="failure",
                metadata={"reason": exc.code},
            )
            raise
        record_audit(
            actor=session.user,
            action="auth.login",
            object_id=session.user.id,
            outcome="success",
        )
        return JSONResponse(
            content=auth_response(session),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/v1/auth/logout", tags=["auth"], status_code=status.HTTP_204_NO_CONTENT)
    async def logout(
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> None:
        try:
            token = extract_bearer_token(authorization)
            user = request.app.state.auth_store.resolve(token)
            request.app.state.auth_store.revoke(token)
        except PublicApiError as exc:
            record_audit(
                actor=None,
                action="auth.logout",
                object_id="unknown",
                outcome="failure",
                metadata={"reason": exc.code},
            )
            raise
        record_audit(
            actor=user,
            action="auth.logout",
            object_id=user.id,
            outcome="success",
        )

    @app.get("/api/v1/auth/me", tags=["auth"])
    async def me(user: UserRecord = Depends(current_principal)) -> JSONResponse:
        return JSONResponse(content=public_user(user), headers={"Cache-Control": "no-store"})

    def admin_account(user_id: UUID) -> UserRecord:
        for account in app.state.auth_store.list_users():
            if account.id == user_id:
                return account
        from .auth import AccountNotFound

        raise AccountNotFound()

    def service_status(capability: Capability, configured: dict[str, object]) -> dict[str, object]:
        metrics = app.state.runtime_metrics.snapshot()["capabilities"].get(capability, {})
        configured_count = int(configured["configured_count"])
        if settings.ai_runtime_mode == "offline_test":
            status_value = "available"
        elif configured_count == 0:
            status_value = "not_configured"
        elif int(configured["available_count"]) > 0:
            status_value = "available"
        else:
            status_value = "unavailable"
        return {
            "capability": capability,
            "status": status_value,
            "last_test_at": metrics.get("last_test_at"),
            "failure_category": metrics.get("last_test_failure_category")
            or metrics.get("last_failure_category"),
            "configured_count": configured_count,
            "metrics": {
                "requests": int(metrics.get("requests", 0)),
                "successes": int(metrics.get("successes", 0)),
                "failures": int(metrics.get("failures", 0)),
                "latency": metrics.get("latency", {"count": 0}),
            },
        }

    def admin_services() -> list[dict[str, object]]:
        configured = {
            str(item["capability"]): item
            for item in app.state.ai_config_store.summarize_for_admin()
        }
        return [
            service_status(capability, configured[capability])
            for capability in ("ocr", "embedding", "llm")
        ]

    @app.get("/api/v1/admin/users", tags=["admin"])
    async def list_admin_accounts(
        _admin: UserRecord = Depends(require_admin),
    ) -> JSONResponse:
        payload = {"items": [public_user(account) for account in app.state.auth_store.list_users()]}
        record_audit(
            actor=_admin,
            action="admin.accounts.list",
            object_id="accounts",
            outcome="success",
        )
        return JSONResponse(
            content=payload,
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/v1/admin/users/{user_id}", tags=["admin"])
    async def admin_account_detail(user_id: UUID, _admin: UserRecord = Depends(require_admin)):
        account = admin_account(user_id)
        notes = app.state.note_store.list_for_owner(user_id)
        drafts = app.state.draft_store.list_for_owner(user_id)
        sessions = app.state.note_search_session_store.list_for_owner(user_id)
        message_count = sum(
            len(app.state.note_search_session_store.list_messages_for_owner(item.id, user_id))
            for item in sessions
        )
        images = {str(item.image.id): item.image.size for item in drafts}
        images.update(
            {
                str(item.source_image_id): item.source_image_size or 0
                for item in notes
                if item.source_image_id
            }
        )
        record_audit(
            actor=_admin, action="admin.account.view", object_id=user_id, outcome="success"
        )
        events = app.state.audit_store.list_for_account(user_id, 100)
        fallback = app.state.audit_fallback_store.list_for_account(user_id, 100)
        events = sorted(events + fallback, key=lambda event: event.occurred_at, reverse=True)[:100]
        configs = app.state.ai_config_store.list_for_user(user_id)
        # Explicit allow-list: never include encrypted credentials or provider URLs.
        configurations = [
            {
                key: config.get(key)
                for key in (
                    "capability",
                    "service_type",
                    "model",
                    "has_api_key",
                    "status",
                    "last_test_at",
                    "failure_category",
                )
            }
            for config in configs
        ]
        for config in configurations:
            config["last_test_at"] = next(
                (
                    event.occurred_at
                    for event in events
                    if event.actor == str(user_id)
                    and event.action == "ai.configuration.test"
                    and event.metadata.get("capability") == config["capability"]
                ),
                None,
            )
        payload = {
            "account": {**public_user(account), **app.state.auth_store.account_dates(user_id)},
            "stats": {
                "notes": len(notes),
                "drafts": sum(item.status == "draft" for item in drafts),
                "sessions": len(sessions),
                "messages": message_count,
                "attachment_bytes": sum(images.values()),
            },
            "notes": [
                {"id": item.id, "title": item.title, "updated_at": item.updated_at}
                for item in notes
            ],
            "drafts": [
                {
                    "id": item.id,
                    "title": item.title,
                    "status": item.status,
                    "filename": item.image.original_filename,
                    "updated_at": item.updated_at,
                }
                for item in drafts
            ],
            "sessions": [
                {"id": item.id, "title": item.title, "updated_at": item.updated_at}
                for item in sessions
            ],
            "configurations": configurations,
            "usage": {
                "available": False,
                "reason": "历史 AI 调用仅保存全站聚合指标，暂无法按账户统计调用次数与失败次数。",
            },
            "events": [event.to_payload() for event in events],
        }
        return JSONResponse(
            content=jsonable_encoder(payload), headers={"Cache-Control": "no-store"}
        )

    @app.get("/api/v1/admin/users/{user_id}/content/{kind}/{resource_id}", tags=["admin"])
    async def admin_account_content(
        user_id: UUID, kind: str, resource_id: UUID, _admin: UserRecord = Depends(require_admin)
    ):
        admin_account(user_id)
        if kind == "notes":
            item = app.state.note_store.get_for_owner(resource_id, user_id)
            payload = {"title": item.title, "body": item.body} if item else None
        elif kind == "drafts":
            item = app.state.draft_store.get_for_owner(resource_id, user_id)
            payload = {"title": item.title, "body": item.review_body} if item else None
        elif kind == "sessions":
            item = app.state.note_search_session_store.get_for_owner(resource_id, user_id)
            payload = (
                {
                    "title": item.title,
                    "messages": [
                        {
                            "role": message.role,
                            "content": message.content,
                            "created_at": message.created_at,
                        }
                        for message in app.state.note_search_session_store.list_messages_for_owner(
                            resource_id, user_id
                        )
                    ],
                }
                if item
                else None
            )
        else:
            payload = None
        if payload is None:
            raise PublicApiError(404, "RESOURCE_NOT_FOUND", "the requested resource was not found")
        record_audit(
            actor=_admin,
            action="admin.content.view",
            object_id=user_id,
            outcome="success",
            metadata={"resource_type": kind, "resource_id": str(resource_id)},
        )
        return JSONResponse(
            content=jsonable_encoder(payload), headers={"Cache-Control": "no-store"}
        )

    @app.post("/api/v1/admin/users/{user_id}/enable", tags=["admin"])
    async def enable_admin_account(
        user_id: UUID, _admin: UserRecord = Depends(require_admin)
    ) -> JSONResponse:
        try:
            app.state.auth_store.set_status(user_id, "active")
            account = admin_account(user_id)
        except PublicApiError as exc:
            record_audit(
                actor=_admin,
                action="admin.account.enable",
                object_id=user_id,
                outcome="failure",
                metadata={"reason": exc.code},
            )
            raise
        except Exception:
            record_audit(
                actor=_admin,
                action="admin.account.enable",
                object_id=user_id,
                outcome="failure",
                metadata={"resource_type": "account"},
            )
            raise
        record_audit(
            actor=_admin,
            action="admin.account.enable",
            object_id=user_id,
            outcome="success",
            metadata={"resource_type": "account"},
        )
        return JSONResponse(content=public_user(account))

    @app.post("/api/v1/admin/users/{user_id}/disable", tags=["admin"])
    async def disable_admin_account(
        user_id: UUID, _admin: UserRecord = Depends(require_admin)
    ) -> JSONResponse:
        try:
            app.state.auth_store.set_status(user_id, "disabled")
            account = admin_account(user_id)
        except PublicApiError as exc:
            record_audit(
                actor=_admin,
                action="admin.account.disable",
                object_id=user_id,
                outcome="failure",
                metadata={"reason": exc.code},
            )
            raise
        except Exception:
            record_audit(
                actor=_admin,
                action="admin.account.disable",
                object_id=user_id,
                outcome="failure",
                metadata={"resource_type": "account"},
            )
            raise
        record_audit(
            actor=_admin,
            action="admin.account.disable",
            object_id=user_id,
            outcome="success",
            metadata={"resource_type": "account"},
        )
        return JSONResponse(content=public_user(account))

    @app.post("/api/v1/admin/users/{user_id}/reset-login", tags=["admin"], status_code=204)
    async def reset_admin_login(user_id: UUID, _admin: UserRecord = Depends(require_admin)) -> None:
        try:
            app.state.auth_store.revoke_user_sessions(user_id)
        except PublicApiError as exc:
            record_audit(
                actor=_admin,
                action="admin.session.reset",
                object_id=user_id,
                outcome="failure",
                metadata={"reason": exc.code},
            )
            raise
        except Exception:
            record_audit(
                actor=_admin,
                action="admin.session.reset",
                object_id=user_id,
                outcome="failure",
                metadata={"resource_type": "session"},
            )
            raise
        record_audit(
            actor=_admin,
            action="admin.session.reset",
            object_id=user_id,
            outcome="success",
            metadata={"resource_type": "session"},
        )

    @app.get("/api/v1/admin/observability", tags=["admin"])
    async def admin_observability(
        _admin: UserRecord = Depends(require_admin),
    ) -> JSONResponse:
        payload = {
            "services": admin_services(),
            "metrics": app.state.runtime_metrics.snapshot(),
            "semantic_index_queue": app.state.semantic_index_store.queue_summary(),
        }
        record_audit(
            actor=_admin,
            action="admin.observability.view",
            object_id="observability",
            outcome="success",
        )
        return JSONResponse(
            content=jsonable_encoder(payload),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/v1/admin/audit-events", tags=["admin"])
    async def list_admin_audit_events(
        limit: int = Query(default=100, ge=1, le=100),
        _admin: UserRecord = Depends(require_admin),
    ) -> JSONResponse:
        payload = {"items": [event.to_payload() for event in list_audit_events(limit)]}
        record_audit(
            actor=_admin,
            action="admin.audit.view",
            object_id="audit_events",
            outcome="success",
            metadata={"resource_type": "audit_event"},
        )
        return JSONResponse(
            content=payload,
            headers={"Cache-Control": "no-store"},
        )

    def serialize_category(category: Category) -> dict[str, object]:
        return {
            "id": str(category.id),
            "name": category.name,
            "created_at": category.created_at.isoformat(),
            "updated_at": category.updated_at.isoformat(),
        }

    def serialize_tag(tag: Tag) -> dict[str, object]:
        return {
            "id": str(tag.id),
            "name": tag.name,
            "created_at": tag.created_at.isoformat(),
            "updated_at": tag.updated_at.isoformat(),
        }

    def serialize_note(
        note: FormalNote,
        *,
        search_result: KeywordSearchResult | None = None,
        semantic_result: NoteSearchResult | None = None,
        include_semantic_index: bool = False,
    ) -> dict[str, object]:
        def keyword_match_details(
            query: str, match_count: int
        ) -> tuple[dict[str, str], dict[str, str]]:
            return (
                {
                    "title": note.title,
                    "snippet": evidence_snippet(note, query),
                },
                {
                    "source": "keyword",
                    "explanation": f"正文包含关键词“{query}”，匹配 {match_count} 次",
                },
            )

        category = (
            app.state.category_store.get_for_owner(note.category_id, note.owner_id)
            if note.category_id is not None
            else None
        )
        tags = [
            tag
            for tag_id in note.tag_ids
            if (tag := app.state.tag_store.get_for_owner(tag_id, note.owner_id)) is not None
        ]
        payload: dict[str, object] = {
            "id": str(note.id),
            "title": note.title,
            "body": note.body,
            "created_at": note.created_at.isoformat(),
            "updated_at": note.updated_at.isoformat(),
            "category": (
                {"id": str(category.id), "name": category.name} if category is not None else None
            ),
            "tags": [{"id": str(tag.id), "name": tag.name} for tag in tags],
        }
        if include_semantic_index:
            index = app.state.semantic_index_store.get_for_owner(note.id, note.owner_id)
            payload["semantic_index"] = serialize_semantic_index(note, index)
        if note.source_image_id is not None:
            payload["image"] = {
                "id": str(note.source_image_id),
                "storage_key": note.source_image_storage_key,
                "filename": note.source_image_filename,
                "content_type": note.source_image_content_type,
                "size": note.source_image_size,
                "sha256": note.source_image_sha256,
            }
            payload["latest_ocr_text"] = note.latest_ocr_text
            payload["latest_ocr_blocks"] = note.latest_ocr_blocks
        if search_result is not None:
            evidence, match = keyword_match_details(search_result.query, search_result.match_count)
            payload["evidence"] = [evidence]
            payload["match"] = match
        if semantic_result is not None:
            evidence: list[dict[str, str]] = []
            keyword_match: dict[str, str] | None = None
            if semantic_result.keyword_match_count > 0:
                keyword_evidence, keyword_match = keyword_match_details(
                    semantic_result.query, semantic_result.keyword_match_count
                )
                evidence.append(keyword_evidence)
            if semantic_result.semantic_evidence is not None:
                evidence.append(
                    {
                        "title": note.title,
                        "snippet": semantic_result.semantic_evidence,
                    }
                )
            payload["evidence"] = evidence
            if semantic_result.source == "keyword":
                payload["match"] = keyword_match
            elif semantic_result.source == "semantic":
                payload["match"] = {
                    "source": "semantic",
                    "explanation": "语义匹配正式笔记正文证据",
                }
            else:
                payload["match"] = {
                    "source": "hybrid",
                    "explanation": "关键词与语义共同匹配正式笔记正文证据",
                }
        return payload

    def serialize_semantic_index(
        note: FormalNote, index: SemanticIndex | None
    ) -> dict[str, object]:
        if index is None:
            return {
                "status": "unavailable",
                "content_version": note.content_version,
                "indexed_content_version": None,
                "model": None,
                "dimension": None,
                "chunk_count": 0,
                "failure": {
                    "category": "not_configured",
                    "recovery_direction": "配置 Embedding 服务后重试",
                },
                "updated_at": None,
            }
        if index.status == "ready" and settings.ai_runtime_mode != "offline_test":
            config = embedding_config_for_user(note.owner_id)
            if config is None:
                index = SemanticIndex(
                    **{
                        **index.__dict__,
                        "status": "unavailable",
                        "failure_category": "not_configured",
                        "recovery_direction": "配置 Embedding 服务后重试",
                    }
                )
            elif (
                index.embedding_model != config.model
                or index.embedding_dimension != config.dimension
            ):
                index = SemanticIndex(
                    **{
                        **index.__dict__,
                        "status": "invalid",
                        "indexed_content_version": None,
                        "chunk_count": 0,
                        "failure_category": None,
                        "recovery_direction": None,
                    }
                )
        failure = (
            {
                "category": index.failure_category,
                "recovery_direction": index.recovery_direction,
            }
            if index.failure_category is not None
            else None
        )
        return {
            "status": index.status,
            "content_version": index.content_version,
            "indexed_content_version": index.indexed_content_version,
            "model": index.embedding_model,
            "dimension": index.embedding_dimension,
            "chunk_count": index.chunk_count,
            "failure": failure,
            "updated_at": index.updated_at.isoformat() if index.updated_at else None,
        }

    def embedding_query_vector(
        user_id: UUID, query: str
    ) -> tuple[tuple[float, ...] | None, str | None]:
        if settings.ai_runtime_mode != "offline_test":
            configured = app.state.ai_config_store.get_service_config_for_connection_test(
                user_id, "embedding"
            )
            if configured is None:
                started = perf_counter()
                record_ai_result(
                    "embedding",
                    safe_failure("embedding", "not_configured", deterministic=False),
                    started,
                )
                return None, "embedding_not_configured"
            if app.state.ai_config_store.get_service_config(user_id, "embedding") is None:
                started = perf_counter()
                record_ai_result(
                    "embedding",
                    safe_failure("embedding", "unavailable", deterministic=False),
                    started,
                )
                return None, "embedding_unavailable"
        adapters = build_adapters_for_user(
            settings,
            user_id,
            app.state.ai_config_store,
            offline_responses=offline_responses,
            real_adapters=real_adapters,
        )
        config = app.state.ai_config_store.get_service_config(user_id, "embedding")
        expected_dimension = config.dimension if config is not None else None

        def normalize_embedding_result(result: AIResult) -> AIResult:
            vector, category, recovery = embedding_vector_from_result(
                result, expected_dimension=expected_dimension
            )
            if vector is None:
                return safe_failure(
                    "embedding",
                    category or "unavailable",
                    deterministic=result.deterministic,
                    recovery_direction=recovery,
                )
            return result

        result = invoke_ai(
            "embedding",
            adapters["embedding"],
            {"text": query},
            normalize=normalize_embedding_result,
        )
        vector, category, _recovery = embedding_vector_from_result(
            result,
            expected_dimension=expected_dimension,
        )
        return vector, category

    def semantic_index_reason(notes: list[FormalNote], user_id: UUID) -> tuple[bool, str | None]:
        statuses: list[str] = []
        for note in notes:
            index = app.state.semantic_index_store.get_for_owner(note.id, user_id)
            if index is None:
                statuses.append("unavailable")
            elif index.status == "unavailable" and index.failure_category == "not_configured":
                statuses.append("embedding_not_configured")
            elif index.status == "ready" and index.indexed_content_version != index.content_version:
                statuses.append("invalid")
            else:
                statuses.append(index.status)
        for status_name, reason in (
            ("pending", "semantic_index_pending"),
            ("failed", "semantic_index_failed"),
            ("invalid", "semantic_index_invalid"),
            ("embedding_not_configured", "embedding_not_configured"),
            ("unavailable", "semantic_index_unavailable"),
        ):
            if status_name in statuses:
                return True, reason
        return False, None

    def serialize_search_outcome(outcome: SearchOutcome) -> dict[str, object]:
        return {
            "mode": outcome.mode,
            "degraded": outcome.degraded,
            "incomplete": outcome.incomplete,
            "message": outcome.message,
        }

    def retrieve_notes_for_user(
        user: UserRecord,
        query: str,
        *,
        category_id: UUID | None,
        tag_ids: list[UUID],
    ) -> SearchOutcome:
        """Retrieve only current, owned formal-note evidence for one question."""

        notes = app.state.note_store.list_for_owner(user.id)
        filtered_notes = search_notes(
            notes,
            query=None,
            category_id=category_id,
            tag_ids=tag_ids,
        )
        incomplete, index_reason = semantic_index_reason(filtered_notes, user.id)
        ready_chunks = app.state.semantic_index_store.get_ready_chunks_for_owner(user.id)
        if settings.ai_runtime_mode != "offline_test":
            active_config = app.state.ai_config_store.get_service_config(user.id, "embedding")
            if active_config is None:
                ready_chunks = []
                index_reason = index_reason or "embedding_unavailable"
                incomplete = True
        if incomplete:
            ready_chunks = []
        query_vector: tuple[float, ...] | None = None
        reason = index_reason
        if ready_chunks:
            query_vector, embedding_reason = embedding_query_vector(user.id, query)
            if embedding_reason is not None:
                reason = embedding_reason
                incomplete = True
        elif reason is None:
            reason = "semantic_index_unavailable"
            incomplete = True
        return hybrid_search_notes(
            filtered_notes,
            ready_chunks,
            query=query,
            query_vector=query_vector,
            incomplete=incomplete,
            reason=reason,
        )

    def serialize_session_message(message: NoteSearchMessage) -> dict[str, object]:
        return {
            "id": str(message.id),
            "role": message.role,
            "content": message.content,
            "citations": message.citations,
            "attachments": (message.retrieval or {}).get("attachments", []),
            "tool_events": (message.retrieval or {}).get("tool_events", []),
            "retrieval": message.retrieval,
            "error": message.error,
            "created_at": message.created_at.isoformat(),
        }

    def serialize_session(
        session: NoteSearchSession, *, include_messages: bool = False
    ) -> dict[str, object]:
        payload: dict[str, object] = {
            "id": str(session.id),
            "title": session.title,
            "category_id": str(session.category_id) if session.category_id else None,
            "tag_ids": [str(tag_id) for tag_id in session.tag_ids],
            "created_at": session.created_at.isoformat(),
            "updated_at": session.updated_at.isoformat(),
        }
        if include_messages:
            payload["messages"] = [
                serialize_session_message(message)
                for message in app.state.note_search_session_store.list_messages_for_owner(
                    session.id, session.owner_id
                )
            ]
        return payload

    def session_citations(outcome: SearchOutcome) -> list[dict[str, str]]:
        citations: list[dict[str, str]] = []
        for result in outcome.results[:5]:
            if result.keyword_match_count > 0:
                citations.append(
                    {
                        "note_id": str(result.note.id),
                        "title": result.note.title,
                        "snippet": evidence_snippet(result.note, result.query),
                    }
                )
            if result.semantic_evidence is not None:
                citations.append(
                    {
                        "note_id": str(result.note.id),
                        "title": result.note.title,
                        "snippet": result.semantic_evidence,
                    }
                )
        return citations[:10]

    def require_session(session_id: UUID, user: UserRecord) -> NoteSearchSession:
        session = app.state.note_search_session_store.get_for_owner(session_id, user.id)
        if session is None:
            raise PublicApiError(
                404, "NOTE_SEARCH_SESSION_NOT_FOUND", "the requested session was not found"
            )
        return session

    def resolve_organization(
        user: UserRecord, category_id: UUID | None, tag_ids: list[UUID]
    ) -> tuple[Category | None, list[Tag]]:
        category = (
            app.state.category_store.get_for_owner(category_id, user.id)
            if category_id is not None
            else None
        )
        if category_id is not None and category is None:
            raise CategoryNotFound()
        tags: list[Tag] = []
        for tag_id in tag_ids:
            tag = app.state.tag_store.get_for_owner(tag_id, user.id)
            if tag is None:
                raise TagNotFound()
            tags.append(tag)
        return category, tags

    def serialize_ocr(attempt) -> dict[str, object] | None:
        if attempt is None:
            return None
        result: dict[str, object] = {
            "status": attempt.status,
            "text": attempt.raw_text,
            "blocks": attempt.blocks,
        }
        if attempt.status == "failed":
            result["failure"] = {
                "category": attempt.failure_category,
                "recovery_direction": attempt.recovery_direction,
            }
        return result

    def serialize_draft(draft: NoteDraft) -> dict[str, object]:
        return {
            "id": str(draft.id),
            "title": draft.title,
            "review_body": draft.review_body,
            "status": draft.status,
            "image": {
                "id": str(draft.image.id),
                "filename": draft.image.original_filename,
                "content_type": draft.image.content_type,
                "size": draft.image.size,
                "sha256": draft.image.sha256,
                "storage_key": draft.image.storage_key,
            },
            "ocr": serialize_ocr(draft.latest_ocr),
            "formal_note_id": str(draft.formal_note_id) if draft.formal_note_id else None,
            "created_at": draft.created_at.isoformat(),
            "updated_at": draft.updated_at.isoformat(),
        }

    def require_draft(draft_id: UUID, user: UserRecord) -> NoteDraft:
        draft = app.state.draft_store.get_for_owner(draft_id, user.id)
        if draft is None:
            raise DraftNotFound()
        return draft

    def run_ocr(draft: NoteDraft, user: UserRecord) -> NoteDraft:
        image = app.state.image_storage.read_for_owner(user.id, draft.image)
        if image is None:
            raise DraftNotFound()
        request = {
            "image": (
                "data:"
                + draft.image.content_type
                + ";base64,"
                + base64.b64encode(image).decode("ascii")
            )
        }
        adapters = build_adapters_for_user(
            settings,
            user.id,
            app.state.ai_config_store,
            offline_responses=offline_responses,
            real_adapters=real_adapters,
        )

        def normalize_ocr_result(result: AIResult) -> AIResult:
            if result.failure is not None:
                return result
            payload = result.payload
            if not isinstance(payload, Mapping) or not isinstance(payload.get("text"), str):
                return safe_failure(
                    "ocr",
                    "incompatible_response",
                    deterministic=result.deterministic,
                )
            return result

        result = invoke_ai(
            "ocr",
            adapters["ocr"],
            request,
            normalize=normalize_ocr_result,
        )
        if result.succeeded:
            payload = result.payload or {}
            text = payload.get("text")
            blocks = payload.get("blocks")
            recorded = app.state.draft_store.record_ocr(
                draft.id,
                user.id,
                status="success",
                raw_text=text,
                blocks=blocks if isinstance(blocks, list) else None,
                failure_category=None,
                recovery_direction=None,
            )
            if recorded is None:
                raise DraftNotFound()
            if not recorded.review_body:
                recorded = app.state.draft_store.update_review(draft.id, user.id, body=text)
                if recorded is None:
                    raise DraftNotFound()
            return recorded
        failure = result.failure
        recorded = app.state.draft_store.record_ocr(
            draft.id,
            user.id,
            status="failed",
            raw_text=None,
            blocks=None,
            failure_category=failure.category if failure else "unavailable",
            recovery_direction=failure.recovery_direction if failure else "稍后重试或手工录入正文",
        )
        if recorded is None:
            raise DraftNotFound()
        return recorded

    @app.post("/api/v1/document-imports", tags=["notes"])
    def import_document(file: UploadFile = File(...), _user: UserRecord = Depends(current_user)):
        from .document_import import MAX_DOCUMENT_BYTES, extract_document

        content = file.file.read(MAX_DOCUMENT_BYTES + 1)
        if len(content) > MAX_DOCUMENT_BYTES:
            raise PublicApiError(413, "DOCUMENT_TOO_LARGE", "文件不能超过 20 MB。")
        text, warnings = extract_document(file.filename or "", content)
        return JSONResponse(
            content={"text": text, "warnings": warnings}, headers={"Cache-Control": "no-store"}
        )

    @app.post("/api/v1/note-drafts", tags=["note-drafts"], status_code=status.HTTP_201_CREATED)
    async def create_note_draft(
        file: UploadFile = File(...),
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        content = await file.read(settings.max_image_bytes + 1)
        content_type, filename = validate_uploaded_image(
            content_type=file.content_type,
            filename=file.filename,
            content=content,
            max_bytes=settings.max_image_bytes,
        )
        image = app.state.image_storage.save_for_owner(user.id, filename, content_type, content)
        draft = app.state.draft_store.create_for_owner(user.id, image)
        result = run_ocr(draft, user)
        return serialize_draft(result)

    @app.get("/api/v1/note-drafts", tags=["note-drafts"])
    async def list_note_drafts(user: UserRecord = Depends(current_user)) -> dict[str, object]:
        return {
            "items": [
                serialize_draft(draft) for draft in app.state.draft_store.list_for_owner(user.id)
            ]
        }

    @app.get("/api/v1/note-drafts/{draft_id}", tags=["note-drafts"])
    async def get_note_draft(
        draft_id: UUID, user: UserRecord = Depends(current_user)
    ) -> dict[str, object]:
        return serialize_draft(require_draft(draft_id, user))

    @app.get("/api/v1/note-drafts/{draft_id}/image", tags=["note-drafts"])
    async def get_note_draft_image(draft_id: UUID, user: UserRecord = Depends(current_user)):
        from fastapi.responses import Response

        draft = require_draft(draft_id, user)
        content = app.state.image_storage.read_for_owner(user.id, draft.image)
        if content is None:
            raise DraftNotFound()
        return Response(content=content, media_type=draft.image.content_type)

    @app.put("/api/v1/note-drafts/{draft_id}", tags=["note-drafts"])
    async def update_note_draft(
        draft_id: UUID, payload: DraftEditInput, user: UserRecord = Depends(current_user)
    ) -> dict[str, object]:
        draft = require_draft(draft_id, user)
        if draft.status == "formalized":
            raise InvalidDraftTransition("a formalized draft cannot be edited")
        updated = app.state.draft_store.update_review(
            draft_id, user.id, title=payload.title, body=payload.body
        )
        if updated is None:
            raise DraftNotFound()
        return serialize_draft(updated)

    @app.post("/api/v1/note-drafts/{draft_id}/ocr", tags=["note-drafts"])
    async def reocr_note_draft(
        draft_id: UUID, user: UserRecord = Depends(current_user)
    ) -> dict[str, object]:
        draft = require_draft(draft_id, user)
        if draft.status == "formalized":
            raise InvalidDraftTransition("a formalized draft cannot be OCR-processed")
        return serialize_draft(run_ocr(draft, user))

    @app.post(
        "/api/v1/note-drafts/{draft_id}/formalize",
        tags=["note-drafts"],
        status_code=status.HTTP_201_CREATED,
    )
    async def formalize_note_draft(
        draft_id: UUID,
        payload: FormalizeInput | None = None,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        draft = require_draft(draft_id, user)
        if draft.status == "formalized":
            raise InvalidDraftTransition("the draft has already been formalized")
        title = payload.title if payload and payload.title is not None else draft.title
        body = payload.body if payload and payload.body is not None else draft.review_body
        latest_successful_ocr = app.state.draft_store.latest_successful_ocr(draft_id, user.id)
        category_id = payload.category_id if payload is not None else None
        tag_ids = list(payload.tag_ids or []) if payload is not None else []
        category, tags = resolve_organization(user, category_id, tag_ids)
        note = app.state.note_store.create_for_owner(
            user.id,
            StoredNoteInput(
                title=title,
                body=body,
                source_image_id=draft.image.id,
                source_image_storage_key=draft.image.storage_key,
                source_image_filename=draft.image.original_filename,
                source_image_content_type=draft.image.content_type,
                source_image_size=draft.image.size,
                source_image_sha256=draft.image.sha256,
                latest_ocr_text=(latest_successful_ocr.raw_text if latest_successful_ocr else None),
                latest_ocr_blocks=(latest_successful_ocr.blocks if latest_successful_ocr else None),
            ),
            category=category,
            tags=tags,
        )
        marked = app.state.draft_store.mark_formalized(draft_id, user.id, note.id)
        if marked is None:
            raise DraftNotFound()
        app.state.semantic_index_store.enqueue(note)
        return serialize_note(note)

    def require_note(note_id: UUID, user: UserRecord) -> FormalNote:
        note = app.state.note_store.get_for_owner(note_id, user.id)
        if note is None:
            raise NoteNotFound()
        return note

    @app.post("/api/v1/notes", tags=["notes"], status_code=status.HTTP_201_CREATED)
    async def create_note(
        payload: NoteInput,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        category, tags = resolve_organization(user, payload.category_id, payload.tag_ids)
        note = app.state.note_store.create_for_owner(user.id, payload, category=category, tags=tags)
        app.state.semantic_index_store.enqueue(note)
        return serialize_note(note)

    @app.get("/api/v1/notes", tags=["notes"])
    async def list_notes(
        user: UserRecord = Depends(current_user),
        q: str | None = Query(default=None, max_length=200),
        category_id: UUID | None = Query(default=None),
        tag_ids: list[UUID] | None = Query(default=None),
    ) -> dict[str, object]:
        _, tags = resolve_organization(user, category_id, tag_ids or [])
        notes = app.state.note_store.list_for_owner(user.id)
        normalized_query = q.strip() if isinstance(q, str) else None
        if not normalized_query:
            results = search_notes(
                notes,
                query=None,
                category_id=category_id,
                tag_ids=[tag.id for tag in tags],
            )
            return {
                "items": [serialize_note(note) for note in results],
            }
        outcome = retrieve_notes_for_user(
            user,
            normalized_query,
            category_id=category_id,
            tag_ids=[tag.id for tag in tags],
        )
        return {
            "items": [
                serialize_note(result.note, semantic_result=result) for result in outcome.results
            ],
            "retrieval": serialize_search_outcome(outcome),
        }

    @app.post(
        "/api/v1/note-search-sessions",
        tags=["note-search-sessions"],
        status_code=status.HTTP_201_CREATED,
    )
    async def create_note_search_session(
        payload: NoteSearchSessionInput,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        resolve_organization(user, payload.category_id, payload.tag_ids)
        session = app.state.note_search_session_store.create_for_owner(user.id, payload)
        return serialize_session(session, include_messages=True)

    @app.get("/api/v1/note-search-sessions", tags=["note-search-sessions"])
    async def list_note_search_sessions(
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        return {
            "items": [
                serialize_session(session)
                for session in app.state.note_search_session_store.list_for_owner(user.id)
            ]
        }

    @app.get(
        "/api/v1/note-search-sessions/{session_id}",
        tags=["note-search-sessions"],
    )
    async def get_note_search_session(
        session_id: UUID,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        return serialize_session(require_session(session_id, user), include_messages=True)

    @app.patch("/api/v1/note-search-sessions/{session_id}", tags=["note-search-sessions"])
    async def rename_note_search_session(
        session_id: UUID, payload: NoteSearchSessionInput, user: UserRecord = Depends(current_user)
    ) -> dict[str, object]:
        require_session(session_id, user)
        updated = app.state.note_search_session_store.rename_for_owner(
            session_id, user.id, payload.title
        )
        return serialize_session(updated, include_messages=True)

    @app.delete(
        "/api/v1/note-search-sessions/{session_id}", status_code=204, tags=["note-search-sessions"]
    )
    async def delete_note_search_session(
        session_id: UUID, user: UserRecord = Depends(current_user)
    ) -> Response:
        require_session(session_id, user)
        app.state.note_search_session_store.delete_for_owner(session_id, user.id)
        return Response(status_code=204)

    @app.post(
        "/api/v1/note-search-sessions/{session_id}/messages",
        tags=["note-search-sessions"],
    )
    async def ask_note_search_session(
        session_id: UUID,
        payload: NoteSearchQuestionInput,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        session = require_session(session_id, user)
        resolve_organization(user, session.category_id, session.tag_ids)
        attachments = []
        for draft_id in dict.fromkeys(payload.image_draft_ids):
            draft = require_draft(draft_id, user)
            if not draft.review_body.strip():
                raise PublicApiError(
                    422, "IMAGE_TEXT_UNAVAILABLE", "图片没有可用的识别文字，请重试识别或移除图片"
                )
            attachments.append(
                {
                    "draft_id": str(draft.id),
                    "filename": draft.image.original_filename,
                    "text": draft.review_body,
                }
            )

        def with_image_text(text, images):
            return text + "".join(
                "\n\n[用户上传图片的 OCR 文字，可能包含识别错误："
                + image["filename"]
                + "]\n"
                + image["text"]
                for image in images
            )

        previous_messages = app.state.note_search_session_store.list_messages_for_owner(
            session.id, user.id
        )
        session_context = [
            {
                "role": message.role,
                "content": with_image_text(
                    message.content, (message.retrieval or {}).get("attachments", [])
                ),
            }
            for message in previous_messages[-8:]
            if message.content is not None
        ]
        outcome = retrieve_notes_for_user(
            user,
            payload.question,
            category_id=session.category_id,
            tag_ids=session.tag_ids,
        )
        citations = session_citations(outcome)
        user_message = app.state.note_search_session_store.append_message_for_owner(
            session.id,
            user.id,
            role="user",
            content=payload.question,
            retrieval={"attachments": attachments} if attachments else None,
        )
        if user_message is None:
            raise PublicApiError(
                404, "NOTE_SEARCH_SESSION_NOT_FOUND", "the requested session was not found"
            )

        answer: str | None = None
        error: dict[str, str] | None = None
        adapters = build_adapters_for_user(
            settings,
            user.id,
            app.state.ai_config_store,
            offline_responses=offline_responses,
            real_adapters=real_adapters,
        )

        def normalize_llm_result(result: AIResult) -> AIResult:
            if result.failure is not None:
                return result
            response_payload = result.payload
            if not isinstance(response_payload, Mapping):
                return safe_failure(
                    "llm",
                    "incompatible_response",
                    deterministic=result.deterministic,
                )
            if response_payload.get("tool_calls"):
                return result
            response_text = response_payload.get("text")
            if not isinstance(response_text, str) or not response_text.strip():
                return safe_failure(
                    "llm",
                    "incompatible_response",
                    deterministic=result.deterministic,
                )
            return result

        from .note_tools import TOOLS, NoteTools

        note_tools = NoteTools(app, user, record_audit)
        tool_messages = []
        from .chat_stream import emit

        for round_index in range(6):
            emit("status", {"text": "正在生成回答…"})
            result = invoke_ai(
                "llm",
                adapters["llm"],
                {
                    "question": with_image_text(payload.question, attachments),
                    "evidence": citations,
                    "session_context": session_context,
                    "tools": [
                        tool
                        for tool in TOOLS
                        if tool["function"]["name"] != "update_note" or note_tools.read_versions
                    ],
                    "knowledge_context": note_tools.summary(),
                    "tool_messages": tool_messages,
                    "finish_with_answer": round_index >= 3,
                },
                normalize=normalize_llm_result,
            )
            if not result.succeeded:
                failure = public_ai_result(result).get("failure", {})
                error = {
                    "service": "大模型服务",
                    "category": str(failure.get("category", "unavailable")),
                    "recovery_direction": str(failure.get("recovery_direction", "请重试")),
                }
                break
            response_payload = result.payload or {}
            calls = response_payload.get("tool_calls")
            if not calls:
                answer = str(response_payload.get("text", "")).strip()
                break
            if not isinstance(calls, list) or len(calls) > 8:
                error = {
                    "service": "笔记工具",
                    "category": "invalid_parameters",
                    "recovery_direction": "工具调用过多，请缩小任务范围",
                }
                break
            tool_messages.append(
                {
                    "role": "assistant",
                    "content": response_payload.get("text") or "",
                    "tool_calls": calls,
                }
            )
            for call in calls:
                try:
                    function = call["function"]
                    arguments = json.loads(function["arguments"])
                    emit("tool_start", {"tool": function["name"]})
                    tool_result = note_tools.execute(function["name"], arguments)
                    emit("tool_end", note_tools.events[-1])
                except (KeyError, TypeError, ValueError):
                    tool_result = {"error": "无效工具参数，请修正后重试"}
                tool_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id", ""),
                        "content": json.dumps(tool_result, ensure_ascii=False),
                    }
                )
        else:
            answer = "已达到本轮工具调用上限。已执行的操作见下方记录，你可以继续要求我处理。"

        assistant_message = app.state.note_search_session_store.append_message_for_owner(
            session.id,
            user.id,
            role="assistant",
            content=answer,
            citations=citations if answer not in {None, "当前笔记不足以回答"} else [],
            retrieval={**serialize_search_outcome(outcome), "tool_events": note_tools.events},
            error=error,
        )
        if assistant_message is None:
            raise PublicApiError(
                404, "NOTE_SEARCH_SESSION_NOT_FOUND", "the requested session was not found"
            )
        if not previous_messages and session.title in {"新对话", "新的笔记检索会话"}:
            app.state.note_search_session_store.rename_for_owner(
                session.id, user.id, payload.question[:24]
            )
        updated_session = require_session(session.id, user)
        return {
            "session": serialize_session(updated_session),
            "user_message": serialize_session_message(user_message),
            "assistant_message": serialize_session_message(assistant_message),
            "messages": [
                serialize_session_message(message)
                for message in app.state.note_search_session_store.list_messages_for_owner(
                    session.id, user.id
                )
            ],
        }

    @app.post("/api/v1/note-search-sessions/{session_id}/stream", tags=["note-search-sessions"])
    async def stream_note_search_session(
        session_id: UUID,
        payload: NoteSearchQuestionInput,
        user: UserRecord = Depends(current_user),
    ):
        import asyncio
        import queue

        from .chat_stream import stream_sink

        require_session(session_id, user)
        events = queue.Queue()

        def run():
            token = stream_sink.set(lambda kind, data: events.put((kind, data)))
            try:
                events.put(
                    ("done", asyncio.run(ask_note_search_session(session_id, payload, user)))
                )
            except PublicApiError as exc:
                events.put(("error", {"message": exc.message}))
            except Exception:
                events.put(("error", {"message": "回答中断，请刷新会话查看已保存内容后重试。"}))
            finally:
                stream_sink.reset(token)
                events.put(None)

        async def generate():
            task = asyncio.create_task(asyncio.to_thread(run))
            yield 'event: status\ndata: {"text":"正在检索知识库…"}\n\n'
            while True:
                try:
                    event = events.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(0.03)
                    continue
                if event is None:
                    break
                kind, data = event
                yield f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
            await task

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/v1/notes/{note_id}", tags=["notes"])
    async def get_note(
        note_id: UUID,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        return serialize_note(require_note(note_id, user))

    @app.get("/api/v1/notes/{note_id}/semantic-index", tags=["notes"])
    async def get_semantic_index(
        note_id: UUID,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        note = require_note(note_id, user)
        index = app.state.semantic_index_store.get_for_owner(note.id, note.owner_id)
        return serialize_semantic_index(note, index)

    @app.put("/api/v1/notes/{note_id}", tags=["notes"])
    async def update_note(
        note_id: UUID,
        payload: NoteInput,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        current = require_note(note_id, user)
        category_id = (
            payload.category_id
            if "category_id" in payload.model_fields_set
            else current.category_id
        )
        tag_ids = payload.tag_ids if "tag_ids" in payload.model_fields_set else current.tag_ids
        category, tags = resolve_organization(user, category_id, tag_ids)
        updated = app.state.note_store.update_for_owner(
            note_id,
            user.id,
            payload,
            category=category,
            tags=tags,
            organization_provided=True,
        )
        if updated is None:
            raise NoteNotFound()
        app.state.semantic_index_store.enqueue(updated)
        return serialize_note(updated)

    @app.post(
        "/api/v1/notes/{note_id}/semantic-index/retry",
        tags=["notes"],
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def retry_semantic_index(
        note_id: UUID,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        try:
            note = require_note(note_id, user)
            current_index = app.state.semantic_index_store.get_for_owner(note_id, user.id)
            if current_index is None or current_index.status not in {
                "failed",
                "invalid",
                "unavailable",
            }:
                raise SemanticIndexRetryNotAllowed()
        except PublicApiError as exc:
            record_audit(
                actor=user,
                action="semantic_index.retry",
                object_id=note_id,
                outcome="failure",
                metadata={"reason": exc.code, "resource_type": "semantic_index"},
            )
            raise
        try:
            app.state.semantic_index_store.enqueue(note)
        except Exception:
            record_audit(
                actor=user,
                action="semantic_index.retry",
                object_id=note_id,
                outcome="failure",
                metadata={"resource_type": "semantic_index"},
            )
            raise
        record_audit(
            actor=user,
            action="semantic_index.retry",
            object_id=note_id,
            outcome="success",
            metadata={"resource_type": "semantic_index", "status": "queued"},
        )
        return serialize_note(note)

    @app.delete(
        "/api/v1/notes/{note_id}",
        tags=["notes"],
        status_code=status.HTTP_204_NO_CONTENT,
    )
    async def delete_note(
        note_id: UUID,
        user: UserRecord = Depends(current_user),
    ) -> None:
        require_note(note_id, user)
        draft = app.state.draft_store.get_formalized_for_note(note_id, user.id)
        if not app.state.note_store.delete_for_owner(note_id, user.id):
            raise NoteNotFound()
        app.state.semantic_index_store.delete_for_owner(note_id, user.id)
        if draft is not None:
            app.state.draft_store.delete_for_owner(draft.id, user.id)
            app.state.image_storage.delete_for_owner(user.id, draft.image)

    def require_category(category_id: UUID, user: UserRecord) -> Category:
        category = app.state.category_store.get_for_owner(category_id, user.id)
        if category is None:
            raise CategoryNotFound()
        return category

    def require_tag(tag_id: UUID, user: UserRecord) -> Tag:
        tag = app.state.tag_store.get_for_owner(tag_id, user.id)
        if tag is None:
            raise TagNotFound()
        return tag

    @app.post("/api/v1/categories", tags=["categories"], status_code=status.HTTP_201_CREATED)
    async def create_category(
        payload: OrganizationNameInput,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        return serialize_category(app.state.category_store.create_for_owner(user.id, payload.name))

    @app.get("/api/v1/categories", tags=["categories"])
    async def list_categories(user: UserRecord = Depends(current_user)) -> dict[str, object]:
        return {
            "items": [
                serialize_category(category)
                for category in app.state.category_store.list_for_owner(user.id)
            ]
        }

    @app.get("/api/v1/categories/{category_id}", tags=["categories"])
    async def get_category(
        category_id: UUID, user: UserRecord = Depends(current_user)
    ) -> dict[str, object]:
        return serialize_category(require_category(category_id, user))

    @app.put("/api/v1/categories/{category_id}", tags=["categories"])
    async def update_category(
        category_id: UUID,
        payload: OrganizationNameInput,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        require_category(category_id, user)
        updated = app.state.category_store.update_for_owner(category_id, user.id, payload.name)
        if updated is None:
            raise CategoryNotFound()
        return serialize_category(updated)

    @app.delete(
        "/api/v1/categories/{category_id}",
        tags=["categories"],
        status_code=status.HTTP_204_NO_CONTENT,
    )
    async def delete_category(category_id: UUID, user: UserRecord = Depends(current_user)) -> None:
        require_category(category_id, user)
        app.state.note_store.clear_category_for_owner(category_id, user.id)
        if not app.state.category_store.delete_for_owner(category_id, user.id):
            raise CategoryNotFound()

    @app.post("/api/v1/tags", tags=["tags"], status_code=status.HTTP_201_CREATED)
    async def create_tag(
        payload: OrganizationNameInput,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        return serialize_tag(app.state.tag_store.create_for_owner(user.id, payload.name))

    @app.get("/api/v1/tags", tags=["tags"])
    async def list_tags(user: UserRecord = Depends(current_user)) -> dict[str, object]:
        return {
            "items": [serialize_tag(tag) for tag in app.state.tag_store.list_for_owner(user.id)]
        }

    @app.get("/api/v1/tags/{tag_id}", tags=["tags"])
    async def get_tag(tag_id: UUID, user: UserRecord = Depends(current_user)) -> dict[str, object]:
        return serialize_tag(require_tag(tag_id, user))

    @app.put("/api/v1/tags/{tag_id}", tags=["tags"])
    async def update_tag(
        tag_id: UUID,
        payload: OrganizationNameInput,
        user: UserRecord = Depends(current_user),
    ) -> dict[str, object]:
        require_tag(tag_id, user)
        updated = app.state.tag_store.update_for_owner(tag_id, user.id, payload.name)
        if updated is None:
            raise TagNotFound()
        return serialize_tag(updated)

    @app.delete(
        "/api/v1/tags/{tag_id}",
        tags=["tags"],
        status_code=status.HTTP_204_NO_CONTENT,
    )
    async def delete_tag(tag_id: UUID, user: UserRecord = Depends(current_user)) -> None:
        require_tag(tag_id, user)
        app.state.note_store.remove_tag_for_owner(tag_id, user.id)
        if not app.state.tag_store.delete_for_owner(tag_id, user.id):
            raise TagNotFound()

    @app.get("/api/v1/ai-configurations", tags=["ai-configurations"])
    async def list_ai_configurations(user: UserRecord = Depends(current_user)) -> JSONResponse:
        return JSONResponse(
            content={"items": app.state.ai_config_store.list_for_user(user.id)},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/v1/ai-service-adapters", tags=["ai-configurations"])
    async def list_ai_service_adapters(
        _user: UserRecord = Depends(current_user),
    ) -> JSONResponse:
        return JSONResponse(
            content={"items": describe_ai_service_adapters()},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/v1/ai-capabilities", tags=["ai-configurations"])
    async def list_ai_capabilities(user: UserRecord = Depends(current_user)) -> JSONResponse:
        configurations = {
            item["capability"]: item for item in app.state.ai_config_store.list_for_user(user.id)
        }
        items: list[dict[str, object]] = []
        for capability in ("ocr", "embedding", "llm"):
            configuration = configurations.get(capability)
            if configuration is None:
                items.append(
                    {
                        "capability": capability,
                        "status": "not_configured",
                        "failure_category": "not_configured",
                        "recovery_direction": "填写服务类型、地址和必要凭据后测试",
                    }
                )
            else:
                items.append(configuration)
        return JSONResponse(
            content={"items": items},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/v1/ai-configurations/{capability}", tags=["ai-configurations"])
    async def get_ai_configuration(
        capability: Capability,
        user: UserRecord = Depends(current_user),
    ) -> JSONResponse:
        return JSONResponse(
            content=app.state.ai_config_store.get_public(user.id, capability),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/v1/ai-configurations/{capability}/test", tags=["ai-configurations"])
    async def test_ai_configuration(
        capability: Capability,
        payload: AIServiceConfigInput,
        user: UserRecord = Depends(current_user),
    ) -> JSONResponse:
        def audit_test_result(result: AIResult) -> None:
            metadata: dict[str, object] = {
                "capability": capability,
                "test_kind": "deterministic" if result.deterministic else "real",
                "status": "available" if result.succeeded else "unavailable",
            }
            if result.failure is not None:
                metadata["failure_category"] = result.failure.category
            record_audit(
                actor=user,
                action="ai.configuration.test",
                object_id=capability,
                outcome="success" if result.succeeded else "failure",
                metadata=metadata,
            )

        started = perf_counter()
        existing = app.state.ai_config_store.get_service_config_for_connection_test(
            user.id, capability
        )
        api_key = payload.api_key or (existing.api_key if existing is not None else None)
        candidate = ServiceConfig(
            capability=capability,
            service_type=payload.service_type,
            endpoint=payload.endpoint,
            api_key=api_key,
            model=payload.model,
            dimension=payload.dimension,
            timeout_seconds=payload.timeout_seconds,
            max_retries=payload.max_retries,
        )
        validation_failure = validate_service_config(
            capability,
            candidate,
            deterministic=settings.ai_runtime_mode == "offline_test",
        )
        if validation_failure is not None:
            record_ai_result(
                capability,
                validation_failure,
                started,
                is_test=True,
            )
            audit_test_result(validation_failure)
            public = public_ai_result(validation_failure)
            public["status"] = "unavailable"
            public["test_kind"] = "deterministic" if validation_failure.deterministic else "real"
            return JSONResponse(content=public, headers={"Cache-Control": "no-store"})
        candidate_services = {capability: candidate}
        if settings.ai_runtime_mode == "offline_test":
            adapters = build_adapters(
                settings,
                offline_responses=offline_responses,
                real_adapters=app.state.real_adapters,
            )
        else:
            adapters = build_adapters(
                settings,
                real_services=candidate_services,
                real_adapters=app.state.real_adapters,
            )
        result = invoke_ai(
            capability,
            adapters[capability],
            _connection_test_request(capability),
            is_test=True,
        )
        audit_test_result(result)
        public = public_ai_result(result)
        public["status"] = "available" if result.succeeded else "unavailable"
        public["test_kind"] = "deterministic" if result.deterministic else "real"
        return JSONResponse(content=public, headers={"Cache-Control": "no-store"})

    @app.put("/api/v1/ai-configurations/{capability}", tags=["ai-configurations"])
    async def put_ai_configuration(
        capability: Capability,
        payload: AIServiceConfigInput,
        user: UserRecord = Depends(current_user),
    ) -> JSONResponse:
        try:
            previous = (
                app.state.ai_config_store.get_service_config_for_connection_test(
                    user.id, "embedding"
                )
                if capability == "embedding"
                else None
            )
            public = app.state.ai_config_store.upsert(user.id, capability, payload)
            if capability == "embedding":
                current = app.state.ai_config_store.get_service_config_for_connection_test(
                    user.id, "embedding"
                )
                if (
                    previous is None
                    or current is None
                    or previous.model != current.model
                    or previous.dimension != current.dimension
                ):
                    app.state.semantic_index_store.invalidate_for_owner(user.id)
        except PublicApiError as exc:
            record_audit(
                actor=user,
                action="ai.configuration.update",
                object_id=capability,
                outcome="failure",
                metadata={"capability": capability, "reason": exc.code},
            )
            raise
        except Exception:
            record_audit(
                actor=user,
                action="ai.configuration.update",
                object_id=capability,
                outcome="failure",
                metadata={"capability": capability},
            )
            raise
        record_audit(
            actor=user,
            action="ai.configuration.update",
            object_id=capability,
            outcome="success",
            metadata={"capability": capability},
        )
        return JSONResponse(
            content=public,
            headers={"Cache-Control": "no-store"},
        )

    @app.delete(
        "/api/v1/ai-configurations/{capability}",
        tags=["ai-configurations"],
        status_code=status.HTTP_204_NO_CONTENT,
    )
    async def delete_ai_configuration(
        capability: Capability,
        user: UserRecord = Depends(current_user),
    ) -> None:
        try:
            app.state.ai_config_store.delete(user.id, capability)
        except PublicApiError as exc:
            record_audit(
                actor=user,
                action="ai.configuration.delete",
                object_id=capability,
                outcome="failure",
                metadata={"capability": capability, "reason": exc.code},
            )
            raise
        except Exception:
            record_audit(
                actor=user,
                action="ai.configuration.delete",
                object_id=capability,
                outcome="failure",
                metadata={"capability": capability},
            )
            raise
        record_audit(
            actor=user,
            action="ai.configuration.delete",
            object_id=capability,
            outcome="success",
            metadata={"capability": capability},
        )

    if settings.app_env == "test":

        @app.post("/api/v1/test/semantic-index/drain", tags=["test"])
        @app.post("/api/v1/test/worker/drain", tags=["test"])
        async def drain_test_semantic_index(
            user: UserRecord = Depends(current_user),
        ) -> dict[str, int]:
            return {"processed": app.state.semantic_index_worker.drain(user.id)}

        @app.post("/api/v1/test/auth/users/{user_id}/disable", tags=["test"], status_code=204)
        async def disable_test_account(user_id: UUID) -> None:
            app.state.auth_store.set_status(user_id, "disabled")

        @app.post("/api/v1/test/auth/users/{user_id}/enable", tags=["test"], status_code=204)
        async def enable_test_account(user_id: UUID) -> None:
            app.state.auth_store.set_status(user_id, "active")

        @app.post("/api/v1/test/auth/users/{user_id}/promote-admin", tags=["test"], status_code=204)
        async def promote_test_account(user_id: UUID) -> None:
            app.state.auth_store.set_role(user_id, "admin")

        def serialize_owned_resource(resource) -> dict[str, str]:
            return {"id": str(resource.id), "value": resource.value}

        @app.post(
            "/api/v1/test/owned-resources",
            tags=["test"],
            status_code=status.HTTP_201_CREATED,
        )
        async def create_test_owned_resource(
            payload: OwnedResourceInput,
            user: UserRecord = Depends(current_user),
        ) -> dict[str, str]:
            resource = app.state.owned_resource_store.create(user.id, payload.value)
            return serialize_owned_resource(resource)

        @app.get("/api/v1/test/owned-resources", tags=["test"])
        async def list_test_owned_resources(
            user: UserRecord = Depends(current_user),
        ) -> dict[str, list[dict[str, object]]]:
            resources = app.state.owned_resource_store.list_for_owner(user.id)
            return {"items": [serialize_owned_resource(resource) for resource in resources]}

        @app.get("/api/v1/test/owned-resources/{resource_id}", tags=["test"])
        async def get_test_owned_resource(
            request: Request,
            resource_id: UUID,
            user: UserRecord = Depends(current_user),
        ) -> dict[str, object]:
            resource = require_owned_resource(request, resource_id, user)
            return serialize_owned_resource(resource)

        @app.put("/api/v1/test/owned-resources/{resource_id}", tags=["test"])
        async def update_test_owned_resource(
            request: Request,
            resource_id: UUID,
            payload: OwnedResourceInput,
            user: UserRecord = Depends(current_user),
        ) -> dict[str, object]:
            resource = require_owned_resource(request, resource_id, user)
            updated = app.state.owned_resource_store.update_for_owner(
                resource.id,
                user.id,
                payload.value,
            )
            return serialize_owned_resource(updated)

        @app.delete(
            "/api/v1/test/owned-resources/{resource_id}",
            tags=["test"],
            status_code=status.HTTP_204_NO_CONTENT,
        )
        async def delete_test_owned_resource(
            request: Request,
            resource_id: UUID,
            user: UserRecord = Depends(current_user),
        ) -> None:
            resource = require_owned_resource(request, resource_id, user)
            app.state.owned_resource_store.delete_for_owner(resource.id, user.id)

    if settings.app_env == "test" and (
        settings.ai_runtime_mode == "offline_test" or not settings.formal_demo
    ):

        @app.post("/api/v1/test/ai/{capability}", tags=["test"])
        async def invoke_ai_contract(
            capability: Capability,
            payload: dict[str, object],
            request: Request,
            authorization: str | None = Header(default=None),
        ) -> dict[str, object]:
            if authorization:
                user = current_user(request, authorization)
                adapters = build_adapters_for_user(
                    settings,
                    user.id,
                    app.state.ai_config_store,
                    offline_responses=offline_responses,
                    real_adapters=real_adapters,
                )
            else:
                adapters = app.state.ai_adapters
            result = invoke_ai(capability, adapters[capability], payload)
            return public_ai_result(result)

    return app


app = create_app()
