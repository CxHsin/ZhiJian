from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from typing import Any
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from app.ai import (
    AIFailure,
    AIResult,
    EmbeddingSuccess,
    LLMSuccess,
    OCRSuccess,
    OCRTextBlock,
    ServiceConfig,
)
from app.config import Settings
from app.main import create_app


@dataclass
class _StubState:
    responses: list[tuple[int, object]] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)
    lock: Lock = field(default_factory=Lock)


class _RecordingHTTPServer(ThreadingHTTPServer):
    state: _StubState


class _RecordingHandler(BaseHTTPRequestHandler):
    server: _RecordingHTTPServer

    def do_POST(self) -> None:  # noqa: N802 - required by BaseHTTPRequestHandler
        content_length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(content_length)
        with self.server.state.lock:
            self.server.state.requests.append(
                {
                    "path": self.path,
                    "body": raw_body,
                    "headers": dict(self.headers),
                }
            )
            status_code, payload = self.server.state.responses.pop(0)

        if isinstance(payload, bytes):
            response_body = payload
        else:
            response_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response_body)))
        self.end_headers()
        self.wfile.write(response_body)

    def log_message(self, _format: str, *args: object) -> None:
        del args


@pytest.fixture
def real_service() -> Iterator[tuple[str, _StubState]]:
    state = _StubState()
    server = _RecordingHTTPServer(("127.0.0.1", 0), _RecordingHandler)
    server.state = state
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}", state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _real_settings(tmp_path, *, formal_demo: bool = False) -> Settings:
    return Settings(
        app_env="test",
        ai_runtime_mode="real",
        formal_demo=formal_demo,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )


def _config(
    capability: str,
    endpoint: str,
    *,
    model: str | None = None,
    dimension: int | None = None,
    max_retries: int = 0,
) -> ServiceConfig:
    return ServiceConfig(
        capability=capability,  # type: ignore[arg-type]
        service_type="json" if capability == "ocr" else "openai_compatible",
        endpoint=endpoint,
        api_key="configured-secret",
        model=model,
        dimension=dimension,
        max_retries=max_retries,
    )


class _TimeoutAwareTestAdapter:
    def invoke_with_timeout(
        self,
        request: dict[str, object],
        timeout_seconds: float,
    ) -> AIResult:
        del timeout_seconds
        return self.invoke(request)


def test_real_mode_contract_returns_normalized_capabilities(tmp_path) -> None:
    class _StaticAdapter(_TimeoutAwareTestAdapter):
        mode = "real"
        deterministic = False

        def __init__(self, capability: str, result: AIResult) -> None:
            self.capability = capability
            self.result = result

        def invoke(self, request: dict[str, object]) -> AIResult:
            del request
            return self.result

    app = create_app(
        _real_settings(tmp_path),
        offline_responses={"ocr": {"text": "offline-must-not-run"}},
        real_services={
            "ocr": _config("ocr", "http://127.0.0.1:1", model="ocr-model"),
            "embedding": _config(
                "embedding", "http://127.0.0.1:1", model="embedding-model", dimension=3
            ),
            "llm": _config("llm", "http://127.0.0.1:1", model="llm-model"),
        },
        real_adapters={
            "ocr": _StaticAdapter(
                "ocr",
                AIResult.success(
                    "ocr",
                    OCRSuccess(
                        text="真实 OCR",
                        blocks=(OCRTextBlock(text="块", box=(1, 2, 3, 4)),),
                    ).to_payload(),
                    deterministic=False,
                ),
            ),
            "embedding": _StaticAdapter(
                "embedding",
                AIResult.success(
                    "embedding",
                    EmbeddingSuccess(vector=(0.1, 0.2, 0.3), dimension=3).to_payload(),
                    deterministic=False,
                ),
            ),
            "llm": _StaticAdapter(
                "llm",
                AIResult.success(
                    "llm",
                    LLMSuccess(text="真实回答").to_payload(),
                    deterministic=False,
                ),
            ),
        },
    )

    with TestClient(app) as client:
        ocr = client.post("/api/v1/test/ai/ocr", json={"image": "uploaded-image"})
        embedding = client.post("/api/v1/test/ai/embedding", json={"text": "approved chunk"})
        llm = client.post(
            "/api/v1/test/ai/llm",
            json={"question": "问题", "evidence": [{"title": "笔记", "snippet": "证据"}]},
        )

    assert ocr.json() == {
        "capability": "ocr",
        "deterministic": False,
        "payload": {
            "text": "真实 OCR",
            "blocks": [{"text": "块", "box": [1.0, 2.0, 3.0, 4.0]}],
        },
    }
    assert embedding.json() == {
        "capability": "embedding",
        "deterministic": False,
        "payload": {"vector": [0.1, 0.2, 0.3], "dimension": 3},
    }
    assert llm.json() == {
        "capability": "llm",
        "deterministic": False,
        "payload": {"text": "真实回答"},
    }


def test_real_mode_without_configuration_is_unavailable_and_not_fabricated(tmp_path) -> None:
    app = create_app(_real_settings(tmp_path))

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "uploaded-image"})

    assert response.status_code == 200
    assert response.json() == {
        "capability": "ocr",
        "deterministic": False,
        "failure": {
            "category": "not_configured",
            "recovery_direction": "为此能力提供真实服务类型、地址和必要凭据后重试",
        },
    }
    assert "payload" not in response.json()


def test_offline_failure_is_deterministic_but_has_only_safe_failure_fields(test_settings) -> None:
    app = create_app(
        test_settings,
        offline_responses={
            "llm": {
                "failure": {
                    "category": "auth",
                    "recovery_direction": "provider raw error secret-key complete-note-content",
                }
            }
        },
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/llm", json={"question": "question"})

    body = response.json()
    assert body == {
        "capability": "llm",
        "deterministic": True,
        "failure": {
            "category": "authentication",
            "recovery_direction": "检查 API Key 和服务权限后重试",
        },
    }
    assert "secret-key" not in response.text
    assert "complete-note-content" not in response.text


@pytest.mark.parametrize(
    ("status_code", "category", "request_count"),
    [(503, "unavailable", 1), (408, "network_timeout", 3)],
)
def test_timeout_retries_are_limited_and_service_statuses_are_not_retried(
    tmp_path,
    real_service: tuple[str, _StubState],
    status_code: int,
    category: str,
    request_count: int,
) -> None:
    endpoint, state = real_service
    state.responses.extend([(status_code, {"provider_error": "raw-secret"})] * 3)
    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", endpoint, max_retries=2)},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == category
    assert len(state.requests) == request_count
    assert "raw-secret" not in response.text


@pytest.mark.parametrize(
    ("status_code", "category"),
    [(401, "authentication"), (429, "quota"), (400, "invalid_parameters")],
)
def test_auth_quota_and_invalid_failures_are_not_retried(
    tmp_path,
    real_service: tuple[str, _StubState],
    status_code: int,
    category: str,
) -> None:
    endpoint, state = real_service
    state.responses.append((status_code, {"provider_error": "raw-provider-error"}))
    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", endpoint, max_retries=3)},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == category
    assert len(state.requests) == 1
    assert "raw-provider-error" not in response.text


@pytest.mark.parametrize(
    ("capability", "failure_category", "expected_category"),
    [
        ("ocr", "unavailable", "unavailable"),
        ("embedding", "timeout", "network_timeout"),
        ("llm", "malformed_response", "incompatible_response"),
        ("ocr", "quota", "quota"),
        ("embedding", "dimension_mismatch", "dimension_mismatch"),
    ],
)
def test_offline_failure_injections_are_deterministic(
    test_settings, capability: str, failure_category: str, expected_category: str
) -> None:
    app = create_app(
        test_settings,
        offline_responses={
            capability: {"failure": {"category": failure_category}},
        },
    )

    with TestClient(app) as client:
        request = {
            "ocr": {"image": "image"},
            "embedding": {"text": "chunk"},
            "llm": {"question": "question"},
        }[capability]
        response = client.post(f"/api/v1/test/ai/{capability}", json=request)

    assert response.json()["failure"]["category"] == expected_category
    assert response.json()["deterministic"] is True


def test_typed_offline_embedding_result_is_normalized(test_settings) -> None:
    app = create_app(
        test_settings,
        offline_responses={
            "embedding": EmbeddingSuccess(
                vector=(0.1, 0.2, 0.3),
                dimension=2,
            )
        },
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/test/ai/embedding",
            json={"text": "chunk"},
        )

    assert response.json()["failure"]["category"] == "incompatible_response"


def test_configured_real_service_without_api_key_is_unavailable_and_does_not_call_provider(
    tmp_path, real_service: tuple[str, _StubState]
) -> None:
    endpoint, state = real_service
    state.responses.append((200, {"text": "must-not-be-used"}))
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "ocr": ServiceConfig(
                capability="ocr",
                service_type="json",
                endpoint=endpoint,
                api_key=None,
            )
        },
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "not_configured"
    assert state.requests == []


def test_http_500_is_unavailable_and_is_not_retried(
    tmp_path, real_service: tuple[str, _StubState]
) -> None:
    endpoint, state = real_service
    state.responses.append((500, {"provider_error": "raw-provider-error"}))
    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", endpoint, max_retries=3)},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "unavailable"
    assert len(state.requests) == 1
    assert "raw-provider-error" not in response.text


@pytest.mark.parametrize("status_code", [501, 502, 504, 505])
def test_non_retryable_server_statuses_are_unavailable_and_not_retried(
    tmp_path, real_service: tuple[str, _StubState], status_code: int
) -> None:
    endpoint, state = real_service
    state.responses.append((status_code, {"provider_error": "raw-provider-error"}))
    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", endpoint, max_retries=3)},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "unavailable"
    assert len(state.requests) == 1
    assert "raw-provider-error" not in response.text


def test_incompatible_response_and_dimension_mismatch_are_not_retried(
    tmp_path, real_service: tuple[str, _StubState]
) -> None:
    endpoint, state = real_service
    state.responses.append((200, b"not-json"))
    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", endpoint, max_retries=3)},
    )
    with TestClient(app) as client:
        malformed = client.post("/api/v1/test/ai/ocr", json={"image": "image"})
    assert malformed.json()["failure"]["category"] == "incompatible_response"
    assert len(state.requests) == 1

    adapter_calls = 0

    class _MismatchedEmbeddingAdapter(_TimeoutAwareTestAdapter):
        capability = "embedding"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            nonlocal adapter_calls
            del request
            adapter_calls += 1
            return AIResult.success(
                "embedding",
                {"vector": [0.1, 0.2, 0.3], "dimension": 3},
                deterministic=False,
            )

    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "embedding": _config(
                "embedding",
                "http://127.0.0.1:1",
                model="embedding-model",
                dimension=2,
                max_retries=3,
            )
        },
        real_adapters={"embedding": _MismatchedEmbeddingAdapter()},
    )
    with TestClient(app) as client:
        mismatch = client.post("/api/v1/test/ai/embedding", json={"text": "chunk"})
    assert mismatch.json()["failure"]["category"] == "dimension_mismatch"
    assert adapter_calls == 1


def test_real_custom_adapters_receive_minimized_requests_and_no_web_search(
    tmp_path,
) -> None:
    received: dict[str, dict[str, object]] = {}

    class _CapturingAdapter(_TimeoutAwareTestAdapter):
        mode = "real"
        deterministic = False

        def __init__(self, capability: str, result: AIResult) -> None:
            self.capability = capability
            self.result = result

        def invoke(self, request: dict[str, object]) -> AIResult:
            received[self.capability] = request
            return self.result

    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "ocr": _config("ocr", "http://127.0.0.1:1", model="ocr-model"),
            "embedding": _config(
                "embedding", "http://127.0.0.1:1", model="embedding-model", dimension=2
            ),
            "llm": _config("llm", "http://127.0.0.1:1", model="llm-model"),
        },
        real_adapters={
            "ocr": _CapturingAdapter(
                "ocr",
                AIResult.success("ocr", {"text": "ocr"}, deterministic=False),
            ),
            "embedding": _CapturingAdapter(
                "embedding",
                AIResult.success(
                    "embedding",
                    {"vector": [0.1, 0.2], "dimension": 2},
                    deterministic=False,
                ),
            ),
            "llm": _CapturingAdapter(
                "llm",
                AIResult.success("llm", {"text": "answer"}, deterministic=False),
            ),
        },
    )

    with TestClient(app) as client:
        client.post(
            "/api/v1/test/ai/ocr",
            json={
                "image": "uploaded-image",
                "api_key": "input-secret",
                "note_content": "unrelated-note-content",
                "web_search": {"query": "external-search-marker"},
            },
        )
        client.post(
            "/api/v1/test/ai/embedding",
            json={
                "text": "approved chunk",
                "api_key": "input-secret",
                "full_note": "unrelated-full-note",
            },
        )
        client.post(
            "/api/v1/test/ai/llm",
            json={
                "question": "question",
                "evidence": [{"title": "Note", "snippet": "fact", "secret": "evidence-secret"}],
                "session_context": [
                    {"role": "user", "content": "prior", "secret": "context-secret"}
                ],
                "web_search": {"query": "external-search-marker"},
                "provider_key": "input-secret",
            },
        )

    assert received["ocr"] == {"image": "uploaded-image"}
    assert received["embedding"] == {"text": "approved chunk"}
    assert received["llm"] == {
        "question": "question",
        "evidence": [{"title": "Note", "snippet": "fact"}],
        "session_context": [{"role": "user", "content": "prior"}],
    }


class _LeakyFailureAdapter(_TimeoutAwareTestAdapter):
    capability = "ocr"
    mode = "real"
    deterministic = False

    def invoke(self, request: dict[str, object]) -> AIResult:
        del request
        return AIResult.failed(
            "ocr",
            AIFailure(
                category="authentication",
                recovery_direction="raw provider error secret-key complete-note-content",
            ),
            deterministic=False,
        )


def test_public_contract_scrubs_failure_from_explicit_real_adapter(tmp_path) -> None:
    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1")},
        real_adapters={"ocr": _LeakyFailureAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json() == {
        "capability": "ocr",
        "deterministic": False,
        "failure": {
            "category": "authentication",
            "recovery_direction": "检查 API Key 和服务权限后重试",
        },
    }
    assert "secret-key" not in response.text
    assert "complete-note-content" not in response.text


def test_explicit_real_adapter_without_api_key_is_not_used(tmp_path) -> None:
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "ocr": ServiceConfig(
                capability="ocr",
                service_type="json",
                endpoint="http://127.0.0.1:1",
                api_key=None,
            )
        },
        real_adapters={"ocr": _LeakyFailureAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "not_configured"


def test_custom_service_without_api_key_is_not_configured(tmp_path) -> None:
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "ocr": ServiceConfig(
                capability="ocr",
                service_type="vendor_ocr",
                endpoint="http://127.0.0.1:1",
                api_key=None,
            )
        },
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "not_configured"


def test_custom_service_without_api_key_precedes_service_type_validation(tmp_path) -> None:
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "ocr": ServiceConfig(
                capability="ocr",
                service_type="vendor_ocr",
                endpoint="http://127.0.0.1:1",
                api_key="",
            )
        },
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "not_configured"


def test_explicit_real_adapter_supports_custom_service_type(tmp_path) -> None:
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "ocr": ServiceConfig(
                capability="ocr",
                service_type="vendor_ocr",
                endpoint="http://127.0.0.1:1",
                api_key="configured-secret",
            )
        },
        real_adapters={"ocr": _LeakyFailureAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "authentication"


def test_explicit_embedding_adapter_enforces_configured_dimension(tmp_path) -> None:
    class _EmbeddingAdapter(_TimeoutAwareTestAdapter):
        capability = "embedding"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            del request
            return AIResult.success(
                "embedding",
                {"vector": [0.1, 0.2, 0.3], "dimension": 3},
                deterministic=False,
            )

    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "embedding": _config(
                "embedding",
                "http://127.0.0.1:1",
                model="embedding-model",
                dimension=2,
            )
        },
        real_adapters={"embedding": _EmbeddingAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/embedding", json={"text": "chunk"})

    assert response.json()["failure"]["category"] == "dimension_mismatch"


def test_real_adapter_cannot_return_deterministic_result(tmp_path) -> None:
    class _DeterministicAdapter(_TimeoutAwareTestAdapter):
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            del request
            return AIResult.success(
                "ocr",
                {"text": "fabricated"},
                deterministic=True,
            )

    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1")},
        real_adapters={"ocr": _DeterministicAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "incompatible_response"


def test_custom_real_adapter_receives_minimized_request(tmp_path) -> None:
    received: dict[str, object] = {}

    class _CapturingAdapter(_TimeoutAwareTestAdapter):
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            received.update(request)
            return AIResult.success("ocr", {"text": "ocr"}, deterministic=False)

    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1")},
        real_adapters={"ocr": _CapturingAdapter()},
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/test/ai/ocr",
            json={
                "image": "uploaded-image",
                "api_key": "input-secret",
                "full_note": "private-note",
                "web_search": {"query": "external"},
            },
        )

    assert response.json()["payload"] == {"text": "ocr"}
    assert received == {"image": "uploaded-image"}


def test_custom_real_adapter_retries_transport_failure(tmp_path) -> None:
    calls = 0

    class _RetryingAdapter(_TimeoutAwareTestAdapter):
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            nonlocal calls
            del request
            calls += 1
            if calls == 1:
                return AIResult.failed(
                    "ocr",
                    AIFailure(category="network_timeout", recovery_direction="ignored"),
                    deterministic=False,
                )
            return AIResult.success("ocr", {"text": "ocr"}, deterministic=False)

    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1", max_retries=1)},
        real_adapters={"ocr": _RetryingAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["payload"] == {"text": "ocr"}
    assert calls == 2


def test_custom_real_adapter_retries_incomplete_read(tmp_path) -> None:
    calls = 0

    class _TruncatedAdapter(_TimeoutAwareTestAdapter):
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            nonlocal calls
            del request
            calls += 1
            if calls == 1:
                raise IncompleteRead(b"partial")
            return AIResult.success("ocr", {"text": "ocr"}, deterministic=False)

    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1", max_retries=1)},
        real_adapters={"ocr": _TruncatedAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["payload"] == {"text": "ocr"}
    assert calls == 2


def test_custom_real_adapter_maps_http_error_without_retry(tmp_path) -> None:
    calls = 0

    class _AuthenticationAdapter(_TimeoutAwareTestAdapter):
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            nonlocal calls
            del request
            calls += 1
            raise HTTPError("https://provider.example", 401, "unauthorized", {}, None)

    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1", max_retries=3)},
        real_adapters={"ocr": _AuthenticationAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "authentication"
    assert calls == 1


def test_custom_real_adapter_retries_explicitly_retryable_failure(tmp_path) -> None:
    calls = 0

    class _RetryableAdapter(_TimeoutAwareTestAdapter):
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            nonlocal calls
            del request
            calls += 1
            if calls == 1:
                return AIResult.failed(
                    "ocr",
                    AIFailure(
                        category="unavailable",
                        recovery_direction="ignored",
                        retryable=True,
                    ),
                    deterministic=False,
                )
            return AIResult.success("ocr", {"text": "ocr"}, deterministic=False)

    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1", max_retries=1)},
        real_adapters={"ocr": _RetryableAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["payload"] == {"text": "ocr"}
    assert calls == 2


def test_custom_real_adapter_does_not_retry_unrelated_os_error(tmp_path) -> None:
    calls = 0

    class _LocalFailureAdapter(_TimeoutAwareTestAdapter):
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            nonlocal calls
            del request
            calls += 1
            raise PermissionError("local adapter failure")

    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1", max_retries=3)},
        real_adapters={"ocr": _LocalFailureAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "unavailable"
    assert calls == 1


def test_overflowing_embedding_value_is_safe_incompatible_response(tmp_path) -> None:
    class _OverflowAdapter(_TimeoutAwareTestAdapter):
        capability = "embedding"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            del request
            return AIResult.success(
                "embedding",
                {"vector": [10**10000], "dimension": 1},
                deterministic=False,
            )

    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "embedding": _config(
                "embedding",
                "http://127.0.0.1:1",
                model="embedding-model",
                dimension=1,
            )
        },
        real_adapters={"embedding": _OverflowAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/embedding", json={"text": "chunk"})

    assert response.json()["failure"]["category"] == "incompatible_response"


def test_overflowing_ocr_box_value_is_safe_incompatible_response(tmp_path) -> None:
    class _OverflowAdapter(_TimeoutAwareTestAdapter):
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            del request
            return AIResult.success(
                "ocr",
                {
                    "text": "ocr",
                    "blocks": [{"text": "block", "box": [10**10000, 0, 1, 1]}],
                },
                deterministic=False,
            )

    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1")},
        real_adapters={"ocr": _OverflowAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "incompatible_response"


def test_formal_demo_requires_timeout_aware_custom_adapter(tmp_path) -> None:
    settings = Settings(
        app_env="demo",
        ai_runtime_mode="real",
        formal_demo=True,
        storage_root=tmp_path / "app-data",
    )

    class _NoTimeoutAdapter:
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            del request
            return AIResult.success("ocr", {"text": "unexpected"}, deterministic=False)

    with pytest.raises(ValueError, match="invoke_with_timeout"):
        create_app(
            settings,
            real_services={"ocr": _config("ocr", "http://127.0.0.1:1")},
            real_adapters={"ocr": _NoTimeoutAdapter()},
        )


def test_malformed_custom_adapter_result_is_incompatible_response(tmp_path) -> None:
    class _MalformedAdapter(_TimeoutAwareTestAdapter):
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            del request
            return AIResult(
                capability="ocr",
                payload=["not", "a", "mapping"],  # type: ignore[arg-type]
                deterministic=False,
            )

    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1")},
        real_adapters={"ocr": _MalformedAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "incompatible_response"


def test_custom_adapter_non_result_is_incompatible_response(tmp_path) -> None:
    class _NonResultAdapter(_TimeoutAwareTestAdapter):
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult | None:
            del request
            return None

    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1")},
        real_adapters={"ocr": _NonResultAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "incompatible_response"


def test_custom_adapter_missing_input_is_rejected_before_invocation(tmp_path) -> None:
    class _ShouldNotRunAdapter(_TimeoutAwareTestAdapter):
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke(self, request: dict[str, object]) -> AIResult:
            raise AssertionError(f"unexpected request: {request}")

    app = create_app(
        _real_settings(tmp_path),
        real_services={"ocr": _config("ocr", "http://127.0.0.1:1")},
        real_adapters={"ocr": _ShouldNotRunAdapter()},
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": ""})

    assert response.json()["failure"]["category"] == "invalid_parameters"


@pytest.mark.parametrize(
    ("capability", "input_request"),
    [("ocr", {}), ("embedding", {"text": " "}), ("llm", {"question": ""})],
)
def test_offline_adapter_rejects_missing_required_input(
    test_settings, capability: str, input_request: dict[str, object]
) -> None:
    app = create_app(test_settings)

    with TestClient(app) as client:
        response = client.post(f"/api/v1/test/ai/{capability}", json=input_request)

    assert response.json()["failure"]["category"] == "invalid_parameters"
    assert response.json()["deterministic"] is True


def test_embedding_configuration_requires_active_dimension(tmp_path) -> None:
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "embedding": _config("embedding", "http://127.0.0.1:1", model="embedding-model")
        },
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/embedding", json={"text": "chunk"})

    assert response.json()["failure"]["category"] == "invalid_parameters"


def test_fractional_embedding_dimension_is_invalid_parameters(
    tmp_path, real_service: tuple[str, _StubState]
) -> None:
    endpoint, state = real_service
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "embedding": {
                "capability": "embedding",
                "service_type": "openai_compatible",
                "endpoint": endpoint,
                "api_key": "configured-secret",
                "model": "embedding-model",
                "dimension": 2.5,
            }
        },
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/embedding", json={"text": "chunk"})

    assert response.json()["failure"]["category"] == "invalid_parameters"
    assert state.requests == []


def test_explicit_null_max_retries_is_invalid_parameters(
    tmp_path, real_service: tuple[str, _StubState]
) -> None:
    endpoint, state = real_service
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "ocr": {
                "capability": "ocr",
                "service_type": "json",
                "endpoint": endpoint,
                "api_key": "configured-secret",
                "max_retries": None,
            }
        },
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "invalid_parameters"
    assert state.requests == []


def test_offline_mode_is_restricted_to_test_and_development() -> None:
    with pytest.raises(ValueError, match="only allowed in test or development"):
        Settings(app_env="demo", ai_runtime_mode="offline_test")


def test_malformed_real_service_endpoint_is_safe_failure(tmp_path) -> None:
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "ocr": ServiceConfig(
                capability="ocr",
                service_type="json",
                endpoint="http://[::1",
                api_key="configured-secret",
            )
        },
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "invalid_parameters"


def test_malformed_real_service_endpoint_port_is_safe_failure(tmp_path) -> None:
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "ocr": ServiceConfig(
                capability="ocr",
                service_type="json",
                endpoint="http://localhost:not-a-port",
                api_key="configured-secret",
            )
        },
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "invalid_parameters"


def test_whitespace_in_real_service_endpoint_is_invalid_parameters(tmp_path) -> None:
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "ocr": ServiceConfig(
                capability="ocr",
                service_type="json",
                endpoint="http://localhost/ bad",
                api_key="configured-secret",
            )
        },
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "invalid_parameters"


@pytest.mark.parametrize("endpoint", ["http://:80", "http://localhost?", "http://localhost#"])
def test_malformed_real_service_endpoint_is_invalid_parameters(tmp_path, endpoint: str) -> None:
    app = create_app(
        _real_settings(tmp_path),
        real_services={
            "ocr": ServiceConfig(
                capability="ocr",
                service_type="json",
                endpoint=endpoint,
                api_key="configured-secret",
            )
        },
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/test/ai/ocr", json={"image": "image"})

    assert response.json()["failure"]["category"] == "invalid_parameters"


@pytest.mark.parametrize("nested", [False, True])
def test_cloudflare_ocr_native_protocol(real_service, nested) -> None:
    from app.ai import RealServiceAdapter

    endpoint, state = real_service
    payload = {"answer": "笔记测试\nOCR 123"}
    state.responses.append(
        (200, {"success": True, "result": {"result": payload} if nested else payload})
    )
    config = ServiceConfig(
        capability="ocr",
        service_type="cloudflare_ocr",
        endpoint=endpoint + "/client/v4/accounts/test/ai/v1",
        api_key="test-secret",
        model="@cf/moondream/moondream3.1-9B-A2B",
    )
    result = RealServiceAdapter("ocr", config).invoke({"image": "data:image/png;base64,dGVzdA=="})
    assert result.succeeded
    assert result.payload["text"] == "笔记测试\nOCR 123"
    assert (
        state.requests[0]["path"]
        == "/client/v4/accounts/test/ai/run/@cf/moondream/moondream3.1-9B-A2B"
    )
    body = json.loads(state.requests[0]["body"])
    assert body["task"] == "query"
    assert body["reasoning"] is False
    assert body["image"] == "data:image/png;base64,dGVzdA=="
    assert body["question"]
    assert "model" not in body


def test_cloudflare_ocr_empty_provider_result_is_not_success(real_service) -> None:
    from app.ai import RealServiceAdapter

    endpoint, state = real_service
    state.responses.append((200, {"success": True, "result": {}}))
    result = RealServiceAdapter(
        "ocr",
        ServiceConfig(
            capability="ocr",
            service_type="cloudflare_ocr",
            endpoint=endpoint + "/ai/run",
            api_key="test-key",
            model="@cf/moondream/moondream3.1-9B-A2B",
        ),
    ).invoke({"image": "data:image/png;base64,dGVzdA=="})
    assert result.failure.category == "incompatible_response"
