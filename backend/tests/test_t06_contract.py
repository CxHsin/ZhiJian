from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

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


def note_payload(title: str = "读书笔记", body: str = "这是用户确认保存的正文。") -> dict[str, str]:
    return {"title": title, "body": body}


def test_authenticated_user_can_create_list_read_edit_and_delete_a_formal_note(
    client: TestClient,
) -> None:
    user = register(client, "t06-crud@example.com")
    headers = bearer(str(user["access_token"]))

    created = client.post("/api/v1/notes", headers=headers, json=note_payload())
    note_id = created.json()["id"]
    listed = client.get("/api/v1/notes", headers=headers)
    detail = client.get(f"/api/v1/notes/{note_id}", headers=headers)
    updated = client.put(
        f"/api/v1/notes/{note_id}",
        headers=headers,
        json=note_payload("更新后的标题", "下一次读取应看到这份最新确认正文。"),
    )
    reread = client.get(f"/api/v1/notes/{note_id}", headers=headers)
    deleted = client.delete(f"/api/v1/notes/{note_id}", headers=headers)
    after_delete = client.get(f"/api/v1/notes/{note_id}", headers=headers)
    list_after_delete = client.get("/api/v1/notes", headers=headers)

    assert created.status_code == 201
    assert created.json() == {
        "id": note_id,
        "title": "读书笔记",
        "body": "这是用户确认保存的正文。",
        "category": None,
        "tags": [],
        "created_at": created.json()["created_at"],
        "updated_at": created.json()["updated_at"],
    }
    assert listed.status_code == 200
    assert listed.json() == {"items": [created.json()]}
    assert detail.status_code == 200
    assert detail.json() == created.json()
    assert updated.status_code == 200
    assert updated.json()["id"] == note_id
    assert updated.json()["title"] == "更新后的标题"
    assert updated.json()["body"] == "下一次读取应看到这份最新确认正文。"
    assert updated.json()["created_at"] == created.json()["created_at"]
    assert reread.status_code == 200
    assert reread.json() == updated.json()
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert after_delete.status_code == 404
    assert after_delete.json() == {
        "error": {"code": "NOTE_NOT_FOUND", "message": "the requested note was not found"}
    }
    assert list_after_delete.status_code == 200
    assert list_after_delete.json() == {"items": []}


def test_note_create_and_update_reject_invalid_fields_without_persisting_invalid_data(
    client: TestClient,
) -> None:
    user = register(client, "t06-validation@example.com")
    headers = bearer(str(user["access_token"]))

    blank_title = client.post(
        "/api/v1/notes",
        headers=headers,
        json=note_payload("   ", "valid body"),
    )
    missing_body = client.post(
        "/api/v1/notes",
        headers=headers,
        json={"title": "valid title"},
    )
    unexpected_field = client.post(
        "/api/v1/notes",
        headers=headers,
        json={**note_payload(), "owner_id": "should not be accepted"},
    )

    assert blank_title.status_code == 422
    assert missing_body.status_code == 422
    assert unexpected_field.status_code == 422
    expected_error = {
        "error": {"code": "INVALID_REQUEST", "message": "the request fields are invalid"}
    }
    assert blank_title.json() == missing_body.json() == unexpected_field.json() == expected_error
    assert client.get("/api/v1/notes", headers=headers).json() == {"items": []}


def test_note_update_rejects_invalid_fields_without_changing_the_note(
    client: TestClient,
) -> None:
    user = register(client, "t06-update-validation@example.com")
    headers = bearer(str(user["access_token"]))
    created = client.post("/api/v1/notes", headers=headers, json=note_payload())
    note_id = created.json()["id"]

    invalid_update = client.put(
        f"/api/v1/notes/{note_id}",
        headers=headers,
        json=note_payload("   ", "replacement body"),
    )

    assert invalid_update.status_code == 422
    assert invalid_update.json() == {
        "error": {"code": "INVALID_REQUEST", "message": "the request fields are invalid"}
    }
    assert client.get(f"/api/v1/notes/{note_id}", headers=headers).json() == created.json()


def test_formal_note_crud_does_not_require_ai_configuration(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        ai_runtime_mode="real",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )
    with TestClient(create_app(settings)) as client:
        user = register(client, "t06-no-ai@example.com")
        headers = bearer(str(user["access_token"]))
        created = client.post(
            "/api/v1/notes",
            headers=headers,
            json=note_payload("没有 AI 也能保存", "正式笔记不依赖 AI 服务。"),
        )
        listed = client.get("/api/v1/notes", headers=headers)

    assert created.status_code == 201
    assert listed.status_code == 200
    assert listed.json() == {"items": [created.json()]}


def test_formal_notes_are_private_and_cross_user_read_update_delete_are_rejected(
    client: TestClient,
) -> None:
    alice = register(client, "t06-alice@example.com")
    bob = register(client, "t06-bob@example.com")
    alice_headers = bearer(str(alice["access_token"]))
    bob_headers = bearer(str(bob["access_token"]))

    created = client.post(
        "/api/v1/notes",
        headers=alice_headers,
        json=note_payload("Alice 的私有标题", "alice-private-body"),
    )
    note_id = created.json()["id"]

    bob_list = client.get("/api/v1/notes", headers=bob_headers)
    bob_detail = client.get(f"/api/v1/notes/{note_id}", headers=bob_headers)
    bob_update = client.put(
        f"/api/v1/notes/{note_id}",
        headers=bob_headers,
        json=note_payload("Bob 不应覆盖", "bob-must-not-overwrite"),
    )
    bob_delete = client.delete(f"/api/v1/notes/{note_id}", headers=bob_headers)
    alice_detail = client.get(f"/api/v1/notes/{note_id}", headers=alice_headers)

    assert created.status_code == 201
    assert bob_list.status_code == 200
    assert bob_list.json() == {"items": []}
    assert bob_detail.status_code == bob_update.status_code == bob_delete.status_code == 404
    assert bob_detail.json() == {
        "error": {"code": "NOTE_NOT_FOUND", "message": "the requested note was not found"}
    }
    assert "alice-private-body" not in bob_detail.text
    assert alice_detail.status_code == 200
    assert alice_detail.json()["title"] == "Alice 的私有标题"
    assert alice_detail.json()["body"] == "alice-private-body"


def test_notes_require_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/notes").status_code == 401
    assert client.post("/api/v1/notes", json=note_payload()).status_code == 401
