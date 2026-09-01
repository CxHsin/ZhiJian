"""FastAPI application factory for the Wayfinder runtime foundation."""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .ai import Capability, OfflineResponses, build_adapters, describe_ai_runtime
from .config import Settings, get_settings
from .errors import StartupDependencyError
from .migrations import check_database
from .runtime import initialize_runtime_dependencies
from .storage import check_storage

ReadinessProbe = Callable[[Settings], dict[str, object]]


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
    app.state.ai_adapters = build_adapters(
        settings,
        offline_responses=offline_responses,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=["Content-Type"],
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

    if settings.app_env == "test" and settings.ai_runtime_mode == "offline_test":

        @app.post("/api/v1/test/ai/{capability}", tags=["test"])
        async def invoke_offline_ai(
            capability: Capability,
            request: dict[str, object],
        ) -> dict[str, object]:
            result = app.state.ai_adapters[capability].invoke(request)
            return {
                "capability": result.capability,
                "deterministic": result.deterministic,
                "payload": dict(result.payload),
            }

    return app


app = create_app()
