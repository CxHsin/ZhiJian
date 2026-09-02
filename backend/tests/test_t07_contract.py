from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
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


def upload(client: TestClient, headers: dict[str, str], filename: str = "note.png"):
    return client.post(
        "/api/v1/note-drafts",
        headers=headers,
        files={"file": (filename, PNG, "image/png")},
    )


def make_client(
    tmp_path: Path,
    responses: dict[str, object],
    *,
    max_image_bytes: int = 10 * 1024 * 1024,
) -> TestClient:
    settings = Settings(
        app_env="test",
        ai_runtime_mode="offline_test",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
        max_image_bytes=max_image_bytes,
    )
    return TestClient(create_app(settings, offline_responses=responses))


def test_image_upload_creates_private_draft_and_keeps_ocr_provisional(tmp_path: Path) -> None:
    with make_client(
        tmp_path,
        {
            "ocr": {
                "text": "印刷体中文 English",
                "blocks": [{"text": "印刷体中文", "box": [1, 2, 30, 40]}],
            }
        },
    ) as client:
        user = register(client, "t07-success@example.com")
        headers = bearer(str(user["access_token"]))

        created = upload(client, headers)
        draft = created.json()

        assert created.status_code == 201
        assert draft["status"] == "draft"
        assert draft["ocr"]["status"] == "success"
        assert draft["ocr"]["text"] == "印刷体中文 English"
        assert draft["ocr"]["blocks"] == [{"text": "印刷体中文", "box": [1.0, 2.0, 30.0, 40.0]}]
        assert draft["review_body"] == "印刷体中文 English"
        assert draft["image"]["content_type"] == "image/png"
        assert client.get("/api/v1/notes", headers=headers).json() == {"items": []}


def test_ocr_without_positions_remains_editable(tmp_path: Path) -> None:
    with make_client(tmp_path, {"ocr": {"text": "没有坐标也可用"}}) as client:
        user = register(client, "t07-no-blocks@example.com")
        response = upload(client, bearer(str(user["access_token"])))

        assert response.status_code == 201
        assert response.json()["ocr"] == {
            "status": "success",
            "text": "没有坐标也可用",
            "blocks": None,
        }


def test_ocr_failure_preserves_source_and_allows_manual_formalization(tmp_path: Path) -> None:
    with make_client(tmp_path, {"ocr": {"failure": {"category": "network_timeout"}}}) as client:
        user = register(client, "t07-recovery@example.com")
        headers = bearer(str(user["access_token"]))
        failed = upload(client, headers)
        draft = failed.json()
        draft_id = draft["id"]

        assert failed.status_code == 201
        assert draft["ocr"]["status"] == "failed"
        assert draft["ocr"]["failure"]["category"] == "network_timeout"
        assert "provider" not in failed.text
        assert draft["image"]["size"] == len(PNG)

        edited = client.put(
            f"/api/v1/note-drafts/{draft_id}",
            headers=headers,
            json={"title": "手工校对", "body": "OCR 失败后手工录入的正文。"},
        )
        formalized = client.post(
            f"/api/v1/note-drafts/{draft_id}/formalize",
            headers=headers,
        )

        assert edited.status_code == 200
        assert formalized.status_code == 201
        assert formalized.json()["title"] == "手工校对"
        assert formalized.json()["body"] == "OCR 失败后手工录入的正文。"
        assert formalized.json()["image"]["id"] == draft["image"]["id"]
        assert (
            client.get("/api/v1/notes", headers=headers).json()["items"][0]["id"]
            == formalized.json()["id"]
        )


def test_reocr_is_provisional_and_does_not_overwrite_checked_body(tmp_path: Path) -> None:
    responses = {"ocr": {"text": "第一次识别"}}
    with make_client(tmp_path, responses) as client:
        user = register(client, "t07-reocr@example.com")
        headers = bearer(str(user["access_token"]))
        created = upload(client, headers).json()
        draft_id = created["id"]
        client.put(
            f"/api/v1/note-drafts/{draft_id}",
            headers=headers,
            json={"body": "用户已经检查过的正文。"},
        )

        responses["ocr"] = {"text": "重新识别的临时结果"}
        retried = client.post(f"/api/v1/note-drafts/{draft_id}/ocr", headers=headers)
        formalized = client.post(
            f"/api/v1/note-drafts/{draft_id}/formalize",
            headers=headers,
        )

        assert retried.status_code == 200
        assert retried.json()["ocr"]["text"] == "重新识别的临时结果"
        assert retried.json()["review_body"] == "用户已经检查过的正文。"
        assert formalized.status_code == 201
        assert formalized.json()["body"] == "用户已经检查过的正文。"
        assert formalized.json()["latest_ocr_text"] == "重新识别的临时结果"

        assert (
            client.post(f"/api/v1/note-drafts/{draft_id}/ocr", headers=headers).status_code
            == 409
        )


def test_drafts_are_owner_scoped_and_upload_validation_is_safe(tmp_path: Path) -> None:
    with make_client(tmp_path, {"ocr": {"text": "private"}}, max_image_bytes=len(PNG)) as client:
        alice = register(client, "t07-alice@example.com")
        bob = register(client, "t07-bob@example.com")
        alice_headers = bearer(str(alice["access_token"]))
        bob_headers = bearer(str(bob["access_token"]))
        draft = upload(client, alice_headers).json()

        assert (
            client.get(f"/api/v1/note-drafts/{draft['id']}", headers=bob_headers).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/note-drafts/{draft['id']}/image", headers=bob_headers
            ).status_code
            == 404
        )
        assert client.post(
            "/api/v1/note-drafts",
            headers=alice_headers,
            files={"file": ("notes.txt", b"not an image", "text/plain")},
        ).status_code == 415
        assert client.post(
            "/api/v1/note-drafts",
            headers=alice_headers,
            files={"file": ("large.png", PNG + b"x", "image/png")},
        ).status_code == 413


def test_deleting_formalized_note_removes_its_draft_and_image(tmp_path: Path) -> None:
    with make_client(tmp_path, {"ocr": {"text": "source"}}) as client:
        user = register(client, "t07-delete@example.com")
        headers = bearer(str(user["access_token"]))
        draft = upload(client, headers).json()
        formalized = client.post(
            f"/api/v1/note-drafts/{draft['id']}/formalize",
            headers=headers,
            json={"title": "删除测试", "body": "需要一起删除的正文"},
        ).json()

        assert (
            client.delete(f"/api/v1/notes/{formalized['id']}", headers=headers).status_code
            == 204
        )
        assert client.get(f"/api/v1/note-drafts/{draft['id']}", headers=headers).status_code == 404
        assert (
            client.get(
                f"/api/v1/note-drafts/{draft['id']}/image", headers=headers
            ).status_code
            == 404
        )
