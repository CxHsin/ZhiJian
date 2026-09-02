from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.ai import AIFailure, AIResult
from app.audit import InMemoryAuditStore
from app.config import Settings
from app.main import create_app


def register(client: TestClient, email: str) -> dict[str, object]:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery staple"},
    )
    assert response.status_code == 201
    return response.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def make_admin(client: TestClient, user: dict[str, object]) -> str:
    response = client.post(f"/api/v1/test/auth/users/{user['user']['id']}/promote-admin")
    assert response.status_code == 204
    return str(user["access_token"])


class RawFailureAdapter:
    capability = "ocr"
    mode = "real"
    deterministic = False

    def __init__(self) -> None:
        self.result = AIResult.failed(
            "ocr",
            AIFailure("authentication", "raw provider details", retryable=False),
            deterministic=False,
        )

    def invoke_with_timeout(
        self, _request: dict[str, object], _timeout: float
    ) -> AIResult:
        return self.result


class BrokenAuditStore:
    def record(self, **_kwargs: object) -> None:
        raise RuntimeError("database unavailable")

    def list_recent(self, _limit: int) -> list[object]:
        raise RuntimeError("database unavailable")


def audit_events(client: TestClient, token: str) -> list[dict[str, object]]:
    response = client.get("/api/v1/admin/audit-events", headers=bearer(token))
    assert response.status_code == 200
    return response.json()["items"]


def assert_event_shape(events: list[dict[str, object]]) -> None:
    assert events
    for event in events:
        assert set(event) == {
            "id",
            "actor",
            "time",
            "action",
            "object_id",
            "outcome",
            "metadata",
        }
        assert event["actor"]
        assert event["time"]
        assert event["action"]
        assert event["object_id"]
        assert event["outcome"] in {"success", "failure"}
        assert isinstance(event["metadata"], dict)


def test_auth_and_admin_operations_are_audited_and_admin_only(client: TestClient) -> None:
    admin = register(client, "audit-admin@example.com")
    admin_token = make_admin(client, admin)
    user = register(client, "audit-owner@example.com")
    user_token = str(user["access_token"])

    failed_login = client.post(
        "/api/v1/auth/login",
        json={"email": "audit-owner@example.com", "password": "wrong password"},
    )
    assert failed_login.status_code == 401
    successful_login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "audit-owner@example.com",
            "password": "correct horse battery staple",
        },
    )
    assert successful_login.status_code == 200
    login_token = successful_login.json()["access_token"]
    logged_out = client.post("/api/v1/auth/logout", headers=bearer(login_token))
    assert logged_out.status_code == 204

    forbidden = client.get("/api/v1/admin/audit-events", headers=bearer(user_token))
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "ADMIN_REQUIRED"

    accounts = client.get("/api/v1/admin/users", headers=bearer(admin_token))
    assert accounts.status_code == 200
    user_id = str(user["user"]["id"])
    disabled = client.post(
        f"/api/v1/admin/users/{user_id}/disable", headers=bearer(admin_token)
    )
    assert disabled.status_code == 200
    enabled = client.post(
        f"/api/v1/admin/users/{user_id}/enable", headers=bearer(admin_token)
    )
    assert enabled.status_code == 200
    reset = client.post(
        f"/api/v1/admin/users/{user_id}/reset-login", headers=bearer(admin_token)
    )
    assert reset.status_code == 204
    observation = client.get("/api/v1/admin/observability", headers=bearer(admin_token))
    assert observation.status_code == 200

    events = audit_events(client, admin_token)
    assert_event_shape(events)
    actions = {(event["action"], event["outcome"]) for event in events}
    assert ("auth.login", "failure") in actions
    assert ("auth.login", "success") in actions
    assert ("auth.logout", "success") in actions
    assert ("admin.accounts.list", "success") in actions
    assert ("admin.account.disable", "success") in actions
    assert ("admin.account.enable", "success") in actions
    assert ("admin.session.reset", "success") in actions
    assert ("admin.observability.view", "success") in actions
    assert all(event["actor"] != "audit-owner@example.com" for event in events)
    audit_response = client.get(
        "/api/v1/admin/audit-events", headers=bearer(admin_token)
    )
    assert audit_response.status_code == 200
    assert any(
        event["action"] == "admin.audit.view"
        for event in audit_response.json()["items"]
    )
    assert "wrong password" not in audit_response.text


def test_configuration_actions_are_audited_without_secrets(client: TestClient) -> None:
    admin = register(client, "config-audit-admin@example.com")
    admin_token = make_admin(client, admin)
    user = register(client, "config-audit-owner@example.com")
    user_headers = bearer(str(user["access_token"]))

    configuration = {
        "service_type": "json",
        "endpoint": "https://provider.example/ocr",
        "api_key": "super-secret-api-key",
    }
    saved = client.put(
        "/api/v1/ai-configurations/ocr", headers=user_headers, json=configuration
    )
    assert saved.status_code == 200
    tested = client.post(
        "/api/v1/ai-configurations/ocr/test",
        headers=user_headers,
        json=configuration,
    )
    assert tested.status_code == 200
    failed_test = client.post(
        "/api/v1/ai-configurations/ocr/test",
        headers=user_headers,
        json={**configuration, "endpoint": "invalid endpoint"},
    )
    assert failed_test.status_code == 200
    assert failed_test.json()["failure"]["category"] == "invalid_parameters"
    deleted = client.delete("/api/v1/ai-configurations/ocr", headers=user_headers)
    assert deleted.status_code == 204

    response = client.get("/api/v1/admin/audit-events", headers=bearer(admin_token))
    assert response.status_code == 200
    events = response.json()["items"]
    assert_event_shape(events)
    config_events = [
        event
        for event in events
        if event["action"] in {
            "ai.configuration.update",
            "ai.configuration.test",
            "ai.configuration.delete",
        }
    ]
    assert {(event["action"], event["outcome"]) for event in config_events} == {
        ("ai.configuration.update", "success"),
        ("ai.configuration.test", "success"),
        ("ai.configuration.test", "failure"),
        ("ai.configuration.delete", "success"),
    }
    assert all(event["object_id"] == "ocr" for event in config_events)
    assert "super-secret-api-key" not in response.text
    assert "provider.example" not in response.text


def test_semantic_retry_records_success_and_failure_without_note_content(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        ai_runtime_mode="real",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )
    with TestClient(create_app(settings)) as client:
        admin = register(client, "retry-audit-admin@example.com")
        admin_token = make_admin(client, admin)
        user = register(client, "retry-audit-owner@example.com")
        user_headers = bearer(str(user["access_token"]))
        note = client.post(
            "/api/v1/notes",
            headers=user_headers,
            json={"title": "private retry title", "body": "private retry evidence"},
        )
        assert note.status_code == 201
        note_id = note.json()["id"]

        not_ready = client.post(
            f"/api/v1/notes/{note_id}/semantic-index/retry", headers=user_headers
        )
        assert not_ready.status_code == 409
        drained = client.post("/api/v1/test/semantic-index/drain", headers=user_headers)
        assert drained.status_code == 200
        retry = client.post(
            f"/api/v1/notes/{note_id}/semantic-index/retry", headers=user_headers
        )
        assert retry.status_code == 202

        events = audit_events(client, admin_token)
        retry_events = [event for event in events if event["action"] == "semantic_index.retry"]
        assert {(event["outcome"], event["object_id"]) for event in retry_events} == {
            ("failure", note_id),
            ("success", note_id),
        }
        assert all(
            event["metadata"].get("resource_type") == "semantic_index"
            for event in retry_events
        )
        response_text = client.get(
            "/api/v1/admin/audit-events", headers=bearer(admin_token)
        ).text
        assert "private retry title" not in response_text
        assert "private retry evidence" not in response_text


def test_private_image_and_conversation_content_do_not_enter_audit_response(
    tmp_path: Path,
) -> None:
    png = (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\x0dIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x04\x00\x00\x00\xb5\x1c\x0c\x02\x00\x00\x00\x0bIDAT"
        b"\x08\xd7c\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99="
        b"\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    settings = Settings(
        app_env="test",
        ai_runtime_mode="real",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )
    with TestClient(create_app(settings)) as client:
        admin = register(client, "content-audit-admin@example.com")
        admin_token = make_admin(client, admin)
        user = register(client, "content-audit-user@example.com")
        user_headers = bearer(str(user["access_token"]))
        draft = client.post(
            "/api/v1/note-drafts",
            headers=user_headers,
            files={"file": ("private-image.png", png, "image/png")},
        )
        assert draft.status_code == 201
        session = client.post(
            "/api/v1/note-search-sessions",
            headers=user_headers,
            json={"title": "private session"},
        )
        assert session.status_code == 201
        message = client.post(
            f"/api/v1/note-search-sessions/{session.json()['id']}/messages",
            headers=user_headers,
            json={"question": "private question"},
        )
        assert message.status_code == 200

        response = client.get("/api/v1/admin/audit-events", headers=bearer(admin_token))
        assert response.status_code == 200
        assert "private-image.png" not in response.text
        assert "private session" not in response.text
        assert "private question" not in response.text
        assert "private answer" not in response.text
        assert "private evidence" not in response.text


def test_provider_raw_error_does_not_enter_audit_event_or_response(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        ai_runtime_mode="real",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )
    with TestClient(create_app(settings, real_adapters={"ocr": RawFailureAdapter()})) as client:
        admin = register(client, "provider-audit-admin@example.com")
        admin_token = make_admin(client, admin)
        user = register(client, "provider-audit-user@example.com")
        user_headers = bearer(str(user["access_token"]))
        test_response = client.post(
            "/api/v1/ai-configurations/ocr/test",
            headers=user_headers,
            json={
                "service_type": "json",
                "endpoint": "https://provider.example/ocr",
                "api_key": "provider-secret",
            },
        )
        assert test_response.status_code == 200
        assert test_response.json()["failure"]["category"] == "authentication"
        assert "raw provider details" not in test_response.text

        audit_response = client.get(
            "/api/v1/admin/audit-events", headers=bearer(admin_token)
        )
        assert audit_response.status_code == 200
        assert "raw provider details" not in audit_response.text
        assert "provider-secret" not in audit_response.text


def test_audit_storage_failure_keeps_business_request_safe_and_uses_fallback(
    tmp_path: Path,
) -> None:
    settings = Settings(
        app_env="test",
        ai_runtime_mode="offline_test",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )
    with TestClient(create_app(settings, audit_store=BrokenAuditStore())) as client:
        admin = register(client, "fallback-audit-admin@example.com")
        admin_token = make_admin(client, admin)
        login = client.post(
            "/api/v1/auth/login",
            json={
                "email": "fallback-audit-admin@example.com",
                "password": "correct horse battery staple",
            },
        )
        assert login.status_code == 200
        response = client.get("/api/v1/admin/audit-events", headers=bearer(admin_token))
        assert response.status_code == 200
        assert any(event["action"] == "auth.login" for event in response.json()["items"])


def test_audit_store_drops_unknown_and_content_like_metadata() -> None:
    store = InMemoryAuditStore()
    event = store.record(
        actor="actor-id",
        action="operation",
        object_id="object-id",
        outcome="failure",
        metadata={
            "reason": "complete private note content",
            "password": "never-store-this",
            "api_key": "never-store-this",
            "question": "private question",
            "answer": "private answer",
            "evidence": "private evidence",
            "image": "private image bytes",
            "status": "unavailable",
        },
    )

    assert event.metadata == {"reason": "redacted", "status": "unavailable"}
