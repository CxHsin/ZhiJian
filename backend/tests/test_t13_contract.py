from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\x0dIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x04\x00\x00\x00\xb5\x1c\x0c\x02\x00\x00\x00\x0bIDAT"
    b"\x08\xd7c\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99="
    b"\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
)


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


def test_admin_can_manage_accounts_and_reset_login(client: TestClient) -> None:
    admin = register(client, "admin@example.com")
    other = register(client, "other@example.com")
    admin_token = make_admin(client, admin)
    other_token = str(other["access_token"])
    other_id = str(other["user"]["id"])

    accounts = client.get("/api/v1/admin/users", headers=bearer(admin_token))
    assert accounts.status_code == 200
    assert {item["email"] for item in accounts.json()["items"]} == {
        "admin@example.com",
        "other@example.com",
    }
    assert all("password" not in item for item in accounts.json()["items"])

    disabled = client.post(f"/api/v1/admin/users/{other_id}/disable", headers=bearer(admin_token))
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "disabled"
    assert client.get("/api/v1/auth/me", headers=bearer(other_token)).status_code == 403

    enabled = client.post(f"/api/v1/admin/users/{other_id}/enable", headers=bearer(admin_token))
    assert enabled.status_code == 200
    assert enabled.json()["status"] == "active"
    restored = client.get("/api/v1/auth/me", headers=bearer(other_token))
    assert restored.status_code == 200

    reset = client.post(f"/api/v1/admin/users/{other_id}/reset-login", headers=bearer(admin_token))
    assert reset.status_code == 204
    assert client.get("/api/v1/auth/me", headers=bearer(other_token)).status_code == 401


def test_admin_observability_is_aggregate_and_redacted(client: TestClient) -> None:
    admin = register(client, "ops@example.com")
    regular = register(client, "operator@example.com")
    admin_token = make_admin(client, admin)
    ai_test = client.post(
        "/api/v1/ai-configurations/ocr/test",
        headers=bearer(str(regular["access_token"])),
        json={
            "service_type": "json",
            "endpoint": "https://provider.example/ocr",
            "api_key": "user-secret",
        },
    )
    assert ai_test.status_code == 200
    assert ai_test.json()["status"] == "available"
    ai_test = client.post(
        "/api/v1/test/ai/ocr",
        headers=bearer(admin_token),
        json={"image": "private-image-input"},
    )
    assert ai_test.status_code == 403

    observation = client.get("/api/v1/admin/observability", headers=bearer(admin_token))
    assert observation.status_code == 200
    body = observation.json()
    assert {item["capability"] for item in body["services"]} == {"ocr", "embedding", "llm"}
    assert set(body["metrics"]) == {"requests", "successes", "failures", "latency", "capabilities"}
    assert set(body["semantic_index_queue"]) == {
        "pending",
        "processing",
        "completed",
        "failed",
        "superseded",
    }
    ocr = next(item for item in body["services"] if item["capability"] == "ocr")
    assert ocr["status"] == "available"
    assert ocr["last_test_at"] is not None
    assert ocr["metrics"]["requests"] == 1
    assert ocr["metrics"]["successes"] == 1
    assert "private-image-input" not in observation.text
    assert "response" not in observation.text.lower()
    assert "provider" not in observation.text.lower()


def test_runtime_metrics_include_normal_ai_calls(client: TestClient) -> None:
    admin = register(client, "metrics-admin@example.com")
    regular = register(client, "metrics-user@example.com")
    admin_token = make_admin(client, admin)
    regular_headers = bearer(str(regular["access_token"]))

    embedding = client.post(
        "/api/v1/test/ai/embedding",
        headers=regular_headers,
        json={"text": "metric query"},
    )
    assert embedding.status_code == 200

    note = client.post(
        "/api/v1/notes",
        headers=regular_headers,
        json={"title": "Metric note", "body": "metric evidence"},
    )
    assert note.status_code == 201
    session = client.post(
        "/api/v1/note-search-sessions",
        headers=regular_headers,
        json={"title": "Metric session"},
    )
    assert session.status_code == 201
    answer = client.post(
        f"/api/v1/note-search-sessions/{session.json()['id']}/messages",
        headers=regular_headers,
        json={"question": "evidence"},
    )
    assert answer.status_code == 200
    drain = client.post("/api/v1/test/semantic-index/drain", headers=regular_headers)
    assert drain.status_code == 200
    assert drain.json()["processed"] >= 1

    draft = client.post(
        "/api/v1/note-drafts",
        headers=regular_headers,
        files={"file": ("metric.png", PNG, "image/png")},
    )
    assert draft.status_code == 201

    observation = client.get("/api/v1/admin/observability", headers=bearer(admin_token))
    assert observation.status_code == 200
    capabilities = observation.json()["metrics"]["capabilities"]
    assert capabilities["embedding"]["requests"] >= 1
    assert capabilities["llm"]["requests"] >= 1
    assert capabilities["ocr"]["requests"] >= 1
    assert capabilities["embedding"]["requests"] >= 2


def test_admin_real_service_status_requires_verified_configuration(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        ai_runtime_mode="real",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )
    with TestClient(create_app(settings)) as client:
        admin = register(client, "real-status-admin@example.com")
        owner = register(client, "real-status-owner@example.com")
        admin_token = make_admin(client, admin)
        saved = client.put(
            "/api/v1/ai-configurations/ocr",
            headers=bearer(str(owner["access_token"])),
            json={
                "service_type": "json",
                "endpoint": "https://provider.example/ocr",
                "api_key": "owner-secret",
            },
        )
        assert saved.status_code == 200
        assert saved.json()["status"] == "unavailable"

        observation = client.get("/api/v1/admin/observability", headers=bearer(admin_token))

    assert observation.status_code == 200
    ocr = next(item for item in observation.json()["services"] if item["capability"] == "ocr")
    assert ocr["configured_count"] == 1
    assert ocr["status"] == "unavailable"


def test_admin_cannot_read_or_modify_user_content(client: TestClient) -> None:
    admin = register(client, "content-admin@example.com")
    owner = register(client, "content-owner@example.com")
    admin_token = make_admin(client, admin)
    owner_headers = bearer(str(owner["access_token"]))
    headers = bearer(admin_token)
    note = client.post(
        "/api/v1/notes",
        headers=owner_headers,
        json={"title": "private note", "body": "private evidence"},
    ).json()
    draft = client.post(
        "/api/v1/note-drafts",
        headers=owner_headers,
        files={"file": ("private.png", PNG, "image/png")},
    ).json()
    session = client.post(
        "/api/v1/note-search-sessions",
        headers=owner_headers,
        json={"title": "private session"},
    ).json()
    category = client.post(
        "/api/v1/categories", headers=owner_headers, json={"name": "private category"}
    ).json()
    tag = client.post("/api/v1/tags", headers=owner_headers, json={"name": "private tag"}).json()
    owned_resource = client.post(
        "/api/v1/test/owned-resources",
        headers=owner_headers,
        json={"value": "private resource"},
    ).json()
    ai_configuration = client.put(
        "/api/v1/ai-configurations/ocr",
        headers=owner_headers,
        json={
            "service_type": "json",
            "endpoint": "https://provider.example/ocr",
            "api_key": "private-key",
        },
    )
    assert ai_configuration.status_code == 200

    note_id = note["id"]
    draft_id = draft["id"]
    session_id = session["id"]
    category_id = category["id"]
    tag_id = tag["id"]
    resource_id = owned_resource["id"]
    ai_config = {
        "service_type": "json",
        "endpoint": "https://provider.example/ocr",
        "api_key": "private-key",
        "model": "private-model",
        "dimension": None,
        "timeout_seconds": 10,
        "max_retries": 2,
    }
    content_requests = [
        ("GET", "/api/v1/notes", None, None),
        ("POST", "/api/v1/notes", {"title": "must-not-write", "body": "private"}, None),
        ("GET", "/api/v1/note-drafts", None, None),
        ("POST", "/api/v1/note-drafts", None, {"file": ("private.png", PNG, "image/png")}),
        ("GET", f"/api/v1/note-drafts/{draft_id}", None, None),
        ("GET", f"/api/v1/note-drafts/{draft_id}/image", None, None),
        ("PUT", f"/api/v1/note-drafts/{draft_id}", {"body": "private edit"}, None),
        ("POST", f"/api/v1/note-drafts/{draft_id}/ocr", None, None),
        (
            "POST",
            f"/api/v1/note-drafts/{draft_id}/formalize",
            {"title": "private", "body": "private"},
            None,
        ),
        ("GET", "/api/v1/note-search-sessions", None, None),
        ("POST", "/api/v1/note-search-sessions", {"title": "private"}, None),
        ("GET", f"/api/v1/note-search-sessions/{session_id}", None, None),
        (
            "POST",
            f"/api/v1/note-search-sessions/{session_id}/messages",
            {"question": "private"},
            None,
        ),
        ("GET", f"/api/v1/notes/{note_id}", None, None),
        ("GET", f"/api/v1/notes/{note_id}/semantic-index", None, None),
        ("PUT", f"/api/v1/notes/{note_id}", {"title": "private", "body": "private"}, None),
        ("POST", f"/api/v1/notes/{note_id}/semantic-index/retry", None, None),
        ("DELETE", f"/api/v1/notes/{note_id}", None, None),
        ("POST", "/api/v1/categories", {"name": "private"}, None),
        ("GET", "/api/v1/categories", None, None),
        ("GET", f"/api/v1/categories/{category_id}", None, None),
        ("PUT", f"/api/v1/categories/{category_id}", {"name": "private"}, None),
        ("DELETE", f"/api/v1/categories/{category_id}", None, None),
        ("POST", "/api/v1/tags", {"name": "private"}, None),
        ("GET", "/api/v1/tags", None, None),
        ("GET", f"/api/v1/tags/{tag_id}", None, None),
        ("PUT", f"/api/v1/tags/{tag_id}", {"name": "private"}, None),
        ("DELETE", f"/api/v1/tags/{tag_id}", None, None),
        ("GET", "/api/v1/ai-configurations", None, None),
        ("GET", "/api/v1/ai-service-adapters", None, None),
        ("GET", "/api/v1/ai-capabilities", None, None),
        ("GET", "/api/v1/ai-configurations/ocr", None, None),
        ("POST", "/api/v1/ai-configurations/ocr/test", ai_config, None),
        ("PUT", "/api/v1/ai-configurations/ocr", ai_config, None),
        ("DELETE", "/api/v1/ai-configurations/ocr", None, None),
        ("POST", "/api/v1/test/semantic-index/drain", None, None),
        ("POST", "/api/v1/test/owned-resources", {"value": "private"}, None),
        ("GET", "/api/v1/test/owned-resources", None, None),
        ("GET", f"/api/v1/test/owned-resources/{resource_id}", None, None),
        ("PUT", f"/api/v1/test/owned-resources/{resource_id}", {"value": "private"}, None),
        ("DELETE", f"/api/v1/test/owned-resources/{resource_id}", None, None),
        ("POST", "/api/v1/test/ai/ocr", {"image": "private-image"}, None),
    ]
    for method, path, json_body, files in content_requests:
        kwargs: dict[str, object] = {"headers": headers}
        if json_body is not None:
            kwargs["json"] = json_body
        if files is not None:
            kwargs["files"] = files
        response = client.request(method, path, **kwargs)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["error"]["code"] == "ADMIN_CONTENT_ACCESS_DENIED"


def test_admin_routes_require_admin_role(client: TestClient) -> None:
    user = register(client, "regular@example.com")
    headers = bearer(str(user["access_token"]))
    for path in ("/api/v1/admin/users", "/api/v1/admin/observability"):
        response = client.get(path, headers=headers)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "ADMIN_REQUIRED"


def test_admin_observability_serializes_database_datetime(client: TestClient) -> None:
    from datetime import UTC, datetime

    admin = register(client, "datetime-admin@example.com")
    token = make_admin(client, admin)
    metrics = client.app.state.runtime_metrics
    original_snapshot = metrics.snapshot

    def snapshot_with_datetime():
        result = original_snapshot()
        result["database_timestamp"] = datetime(2026, 11, 22, tzinfo=UTC)
        return result

    metrics.snapshot = snapshot_with_datetime
    response = client.get("/api/v1/admin/observability", headers=bearer(token))
    assert response.status_code == 200
    assert response.json()["metrics"]["database_timestamp"].startswith("2026-11-22")


def test_admin_account_details_and_audited_content(client: TestClient) -> None:
    admin = register(client, "detail-admin@example.com")
    owner = register(client, "detail-owner@example.com")
    stranger = register(client, "detail-stranger@example.com")
    admin_headers = bearer(make_admin(client, admin))
    owner_headers = bearer(str(owner["access_token"]))
    user_id = owner["user"]["id"]
    root = f"/api/v1/admin/users/{user_id}"
    note = client.post(
        "/api/v1/notes",
        headers=owner_headers,
        json={"title": "Private title", "body": "Private note body"},
    ).json()
    session = client.post(
        "/api/v1/note-search-sessions", headers=owner_headers, json={"title": "Private chat"}
    ).json()
    draft = client.post(
        "/api/v1/note-drafts",
        headers=owner_headers,
        files={"file": ("private.png", PNG, "image/png")},
    ).json()
    assert client.get(root, headers=owner_headers).status_code == 403
    assert client.get(root).status_code == 401
    response = client.get(root, headers=admin_headers)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["stats"] == {
        "notes": 1,
        "drafts": 1,
        "sessions": 1,
        "messages": 0,
        "attachment_bytes": len(PNG),
    }
    assert data["notes"][0]["id"] == note["id"]
    assert "Private note body" not in response.text
    assert "password" not in response.text
    assert data["usage"]["available"] is False
    for kind, resource in [("notes", note), ("sessions", session), ("drafts", draft)]:
        path = f"{root}/content/{kind}/{resource['id']}"
        assert client.get(path, headers=owner_headers).status_code == 403
        result = client.get(path, headers=admin_headers)
        assert result.status_code == 200
        assert result.headers["cache-control"] == "no-store"
        wrong_owner = path.replace(user_id, stranger["user"]["id"])
        assert client.get(wrong_owner, headers=admin_headers).status_code == 404
    content = client.get(f"{root}/content/notes/{note['id']}", headers=admin_headers)
    assert content.json()["body"] == "Private note body"
    events = client.get(root, headers=admin_headers).json()["events"]
    view = next(item for item in events if item["action"] == "admin.content.view")
    assert view["actor"] == admin["user"]["id"]
    assert view["metadata"]["resource_id"] == note["id"]
    assert view["metadata"]["resource_type"] == "notes"
    other = client.get(
        f"/api/v1/admin/users/{stranger['user']['id']}", headers=admin_headers
    ).json()
    assert other["stats"]["notes"] == 0
    assert all(item["action"] != "admin.content.view" for item in other["events"])
    assert (
        client.get(
            "/api/v1/admin/users/00000000-0000-0000-0000-000000000000", headers=admin_headers
        ).status_code
        == 404
    )
