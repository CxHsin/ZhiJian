from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
ONE_PIXEL_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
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


def real_test_settings(storage_root: Path) -> Settings:
    return Settings(
        app_env="test",
        ai_runtime_mode="real",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=storage_root,
    )


def make_real_test_client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(real_test_settings(tmp_path / "new-app-data")))


def test_no_api_key_keeps_basic_notes_and_keyword_search_available(tmp_path: Path) -> None:
    with make_real_test_client(tmp_path) as client:
        user = register(client, "t15-no-key@example.com")
        headers = bearer(str(user["access_token"]))

        capabilities = client.get("/api/v1/ai-capabilities", headers=headers)
        assert capabilities.status_code == 200
        assert {item["status"] for item in capabilities.json()["items"]} == {"not_configured"}

        created = client.post(
            "/api/v1/notes",
            headers=headers,
            json={"title": "无密钥基础笔记", "body": "keyword-only demonstration evidence"},
        )
        assert created.status_code == 201

        searched = client.get(
            "/api/v1/notes", headers=headers, params={"q": "demonstration"}
        )
        assert searched.status_code == 200
        assert searched.json()["items"][0]["id"] == created.json()["id"]
        assert searched.json()["retrieval"]["mode"] == "keyword"
        assert searched.json()["retrieval"]["degraded"] is True
        assert searched.json()["retrieval"]["incomplete"] is True
        assert searched.json()["retrieval"]["message"]
        assert "关键词" in searched.json()["retrieval"]["message"]


def test_no_api_key_preserves_image_draft_and_reports_ocr_unavailable(tmp_path: Path) -> None:
    with make_real_test_client(tmp_path) as client:
        user = register(client, "t15-no-ocr-key@example.com")
        headers = bearer(str(user["access_token"]))
        uploaded = client.post(
            "/api/v1/note-drafts",
            headers=headers,
            files={"file": ("source.png", ONE_PIXEL_PNG, "image/png")},
        )

        assert uploaded.status_code == 201
        draft = uploaded.json()
        assert draft["ocr"]["status"] == "failed"
        assert draft["ocr"]["failure"]["category"] == "not_configured"
        assert draft["image"]["filename"] == "source.png"

        edited = client.put(
            f"/api/v1/note-drafts/{draft['id']}",
            headers=headers,
            json={"title": "手工校对图片", "body": "人工录入的正式正文"},
        )
        assert edited.status_code == 200
        formalized = client.post(
            f"/api/v1/note-drafts/{draft['id']}/formalize", headers=headers
        )
        assert formalized.status_code == 201
        assert formalized.json()["body"] == "人工录入的正式正文"


def test_no_api_key_never_fabricates_an_answer(tmp_path: Path) -> None:
    with make_real_test_client(tmp_path) as client:
        user = register(client, "t15-no-llm-key@example.com")
        headers = bearer(str(user["access_token"]))
        client.post(
            "/api/v1/notes",
            headers=headers,
            json={"title": "问答证据", "body": "Wayfinder 使用 PostgreSQL 16。"},
        )
        session = client.post(
            "/api/v1/note-search-sessions",
            headers=headers,
            json={"title": "无密钥问答"},
        )
        assert session.status_code == 201

        response = client.post(
            f"/api/v1/note-search-sessions/{session.json()['id']}/messages",
            headers=headers,
            json={"question": "PostgreSQL"},
        )
        assert response.status_code == 200
        assistant = response.json()["assistant_message"]
        assert assistant["content"] is None
        assert assistant["error"]["service"] == "大模型服务"
        assert assistant["error"]["category"] == "not_configured"
        assert assistant["citations"] == []


def test_new_environment_creates_application_directories(tmp_path: Path) -> None:
    settings = real_test_settings(tmp_path / "fresh" / "app-data")
    with TestClient(create_app(settings)):
        assert (settings.storage_root / "images").is_dir()
        assert (settings.storage_root / "tmp").is_dir()


def test_formal_demo_cannot_use_offline_ai() -> None:
    for values in (
        {"app_env": "demo", "ai_runtime_mode": "offline_test", "formal_demo": False},
        {"app_env": "demo", "ai_runtime_mode": "offline_test", "formal_demo": True},
    ):
        try:
            Settings(**values)
        except ValueError as exc:
            assert "offline_test" in str(exc)
        else:
            raise AssertionError("formal demo must reject offline AI runtime")


def test_deployment_and_browser_smoke_contracts_are_documented() -> None:
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    local_run = (REPO_ROOT / "docs/development/local-run.md").read_text(encoding="utf-8")
    smoke = (REPO_ROOT / "docs/development/browser-smoke.md").read_text(encoding="utf-8")
    browser_script = (REPO_ROOT / "scripts/browser-smoke.mjs").read_text(encoding="utf-8")
    persistence_script = (REPO_ROOT / "scripts/compose-persistence-smoke.mjs").read_text(
        encoding="utf-8"
    )

    for needle in (
        "pgvector/pgvector:pg16",
        "${POSTGRES_DATA_DIR:-./data/postgres}:/var/lib/postgresql/data",
        "${APP_DATA_DIR:-./data/app}:/data",
        "condition: service_healthy",
        "CONFIG_PROTECTION_KEY",
    ):
        assert needle in compose
    for needle in (
        "Python 3.12",
        "Node.js 22 LTS",
        "PostgreSQL 16",
        "标准演示流程",
        "没有 API Key",
        "自动执行",
        "offline_test",
    ):
        assert needle in readme + local_run
    for needle in (
        "注册",
        "登录/退出",
        "文字笔记",
        "图片 OCR",
        "OCR 校对保存",
        "搜索",
        "引用问答",
        "docker compose down",
        "不能显示离线模拟回答",
    ):
        assert needle in smoke
    assert "Playwright" in browser_script
    assert "WAYFINDER_REQUIRE_REAL_AI" in browser_script
    assert "WAYFINDER_SMOKE_EXPECTED_OCR_TEXT" in browser_script
    assert "release acceptance phrase" in browser_script
    assert "连接测试成功" in browser_script
    assert "session-citation" in browser_script
    assert 'execFileSync("docker"' in persistence_script
    assert '["down"]' in persistence_script
    assert '["up", "--build", "-d"]' in persistence_script
    assert "migrations?.status === \"ok\"" in persistence_script
    assert "migrations?.version === \"010_audit_events\"" in persistence_script
    assert "bytesEqual" in persistence_script
    assert "WAYFINDER_REQUIRE_FRESH_STORAGE" in persistence_script
    assert "composePathFromEnvironment" in persistence_script
    assert ".env" in persistence_script

    secret_patterns = (
        r"sk-[A-Za-z0-9]{20,}",
        r"gh[pousr]_[A-Za-z0-9]{20,}",
        r"AIza[A-Za-z0-9_-]{20,}",
    )
    documented = "\n".join((readme, local_run, smoke, compose))
    assert not any(re.search(pattern, documented) for pattern in secret_patterns)
