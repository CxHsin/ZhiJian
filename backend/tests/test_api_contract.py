from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_openapi_exposes_versioned_public_contract(client: TestClient) -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    document = response.json()
    assert document["info"]["version"] == "0.1.0"
    assert "/api/v1/health/live" in document["paths"]
    assert "/api/v1/health/ready" in document["paths"]
    assert "/api/v1/system/runtime" in document["paths"]
    assert "/api/v1/test/ai/{capability}" in document["paths"]
    assert "/api/v1/test/owned-resources" in document["paths"]


def test_liveness_has_small_stable_external_contract(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "api", "version": "0.1.0"}


def test_offline_ai_mode_is_explicitly_test_only(client: TestClient) -> None:
    response = client.get("/api/v1/system/runtime")

    assert response.status_code == 200
    body = response.json()
    assert body["ai_runtime"] == "offline_test"
    assert body["formal_demo"] is False
    assert body["offline_ai_isolation"] == "test-only-deterministic"
    assert body["ai"] == {
        "mode": "offline_test",
        "deterministic": True,
        "formal_demo_eligible": False,
        "offline_test_only": True,
        "capabilities": ["ocr", "embedding", "llm"],
    }


def test_offline_ai_results_are_observable_through_test_http_contract(
    test_settings: Settings,
) -> None:
    app = create_app(
        test_settings,
        offline_responses={
            "ocr": {"text": "校验后的 OCR 文本"},
            "embedding": {"vector": [0.1, 0.2], "dimension": 2},
            "llm": {"text": "基于证据的确定性回答"},
        },
    )

    with TestClient(app) as client:
        ocr = client.post("/api/v1/test/ai/ocr", json={"image": "test-image"})
        embedding = client.post("/api/v1/test/ai/embedding", json={"text": "note"})
        llm = client.post("/api/v1/test/ai/llm", json={"question": "question"})

    assert ocr.status_code == 200
    assert ocr.json() == {
        "capability": "ocr",
        "deterministic": True,
        "payload": {"text": "校验后的 OCR 文本"},
    }
    assert embedding.status_code == 200
    assert embedding.json() == {
        "capability": "embedding",
        "deterministic": True,
        "payload": {"vector": [0.1, 0.2], "dimension": 2},
    }
    assert llm.status_code == 200
    assert llm.json() == {
        "capability": "llm",
        "deterministic": True,
        "payload": {"text": "基于证据的确定性回答"},
    }


def test_offline_ai_test_endpoint_is_not_exposed_in_formal_demo(tmp_path) -> None:
    settings = Settings(
        app_env="demo",
        ai_runtime_mode="real",
        formal_demo=True,
        storage_root=tmp_path / "app-data",
    )
    client = TestClient(create_app(settings))

    response = client.post("/api/v1/test/ai/ocr", json={"image": "test-image"})

    client.close()
    assert response.status_code == 404


def test_readiness_success_is_observable_at_http_boundary(test_settings: Settings) -> None:
    app = create_app(
        test_settings,
        readiness_probe=lambda _settings: {
            "status": "ready",
            "checks": {
                "postgres": {"status": "ok", "postgres_major": 16},
                "pgvector": {"status": "ok", "version": "0.8.0"},
                "migrations": {"status": "ok"},
                "storage": {"status": "ok"},
            },
        },
    )

    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert response.json()["checks"]["pgvector"]["version"] == "0.8.0"


def test_readiness_failure_uses_safe_dependency_error_contract(test_settings: Settings) -> None:
    app = create_app(
        test_settings,
        readiness_probe=lambda _settings: {
            "status": "not_ready",
            "checks": {
                "postgres": {"status": "error", "message": "PostgreSQL is unavailable"},
                "pgvector": {"status": "error", "message": "pgvector extension is required"},
            },
        },
    )

    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["error"] == {
        "code": "DEPENDENCY_UNAVAILABLE",
        "message": "required runtime dependencies are unavailable",
    }
    assert body["checks"]["postgres"]["status"] == "error"
