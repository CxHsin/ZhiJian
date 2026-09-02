from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.ai import EmbeddingSuccess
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


def make_client(
    tmp_path: Path,
    responses: dict[str, object],
    *,
    ai_runtime_mode: str = "offline_test",
) -> TestClient:
    settings = Settings(
        app_env="test",
        ai_runtime_mode=ai_runtime_mode,
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )
    return TestClient(create_app(settings, offline_responses=responses))


def create_note(
    client: TestClient, headers: dict[str, str], title: str, body: str
) -> dict[str, object]:
    response = client.post(
        "/api/v1/notes",
        headers=headers,
        json={"title": title, "body": body},
    )
    assert response.status_code == 201
    return response.json()


def drain(client: TestClient, headers: dict[str, str]) -> dict[str, object]:
    response = client.post("/api/v1/test/semantic-index/drain", headers=headers)
    assert response.status_code == 200
    return response.json()


def get_index(
    client: TestClient, headers: dict[str, str], note_id: str
) -> dict[str, object]:
    response = client.get(f"/api/v1/notes/{note_id}/semantic-index", headers=headers)
    assert response.status_code == 200
    return response.json()


def configure_embedding(
    client: TestClient,
    headers: dict[str, str],
    *,
    model: str = "embedding-model",
    dimension: int = 2,
) -> None:
    response = client.put(
        "/api/v1/ai-configurations/embedding",
        headers=headers,
        json={
            "service_type": "openai_compatible",
            "endpoint": "https://example.test/v1",
            "api_key": "test-secret",
            "model": model,
            "dimension": dimension,
        },
    )
    assert response.status_code == 200


def test_formal_note_index_is_pending_then_ready_through_worker_contract(tmp_path: Path) -> None:
    with make_client(
        tmp_path,
        {"embedding": EmbeddingSuccess(vector=(0.1, 0.2), dimension=2)},
    ) as client:
        user = register(client, "t10-ready@example.com")
        headers = bearer(str(user["access_token"]))

        created = create_note(client, headers, "索引标题", "第一段正式正文。第二段证据。")
        assert get_index(client, headers, str(created["id"]))["status"] == "pending"
        assert get_index(client, headers, str(created["id"]))["content_version"] == 1

        assert drain(client, headers)["processed"] == 1
        ready = client.get(f"/api/v1/notes/{created['id']}", headers=headers)
        assert ready.status_code == 200
        index = get_index(client, headers, str(created["id"]))
        assert index["status"] == "ready"
        assert index["content_version"] == 1
        assert index["indexed_content_version"] == 1
        assert index["dimension"] == 2
        assert index["chunk_count"] >= 1
        assert index["failure"] is None


def test_newer_note_version_wins_over_an_older_pending_job(tmp_path: Path) -> None:
    with make_client(
        tmp_path,
        {"embedding": EmbeddingSuccess(vector=(0.1, 0.2), dimension=2)},
    ) as client:
        user = register(client, "t10-stale-version@example.com")
        headers = bearer(str(user["access_token"]))
        created = create_note(client, headers, "旧标题", "旧正文 target")

        updated_response = client.put(
            f"/api/v1/notes/{created['id']}",
            headers=headers,
            json={"title": "新标题", "body": "新正文 current"},
        )
        assert updated_response.status_code == 200
        assert get_index(client, headers, str(created["id"]))["status"] == "pending"
        assert get_index(client, headers, str(created["id"]))["content_version"] == 2

        assert drain(client, headers)["processed"] == 1
        detail = client.get(f"/api/v1/notes/{created['id']}", headers=headers).json()
        assert detail["title"] == "新标题"
        assert detail["body"] == "新正文 current"
        index = get_index(client, headers, str(created["id"]))
        assert index["status"] == "ready"
        assert index["content_version"] == 2
        assert index["indexed_content_version"] == 2


def test_dimension_mismatch_fails_without_a_vector_and_can_be_retried(
    tmp_path: Path,
) -> None:
    responses: dict[str, object] = {
        "embedding": EmbeddingSuccess(vector=(0.1, 0.2, 0.3), dimension=3)
    }
    with make_client(tmp_path, responses) as client:
        user = register(client, "t10-dimension@example.com")
        headers = bearer(str(user["access_token"]))
        configure_embedding(client, headers, dimension=2)
        created = create_note(client, headers, "维度失败", "需要重试的正式正文")

        drain(client, headers)
        failed = get_index(client, headers, str(created["id"]))
        assert failed["status"] == "failed"
        assert failed["failure"]["category"] == "dimension_mismatch"
        assert failed["chunk_count"] == 0

        responses["embedding"] = EmbeddingSuccess(vector=(0.1, 0.2), dimension=2)
        retried = client.post(
            f"/api/v1/notes/{created['id']}/semantic-index/retry", headers=headers
        )
        assert retried.status_code == 202
        assert get_index(client, headers, str(created["id"]))["status"] == "pending"
        drain(client, headers)
        assert (
            get_index(client, headers, str(created["id"]))["status"]
            == "ready"
        )


def test_index_failure_does_not_rollback_note_or_keyword_search(tmp_path: Path) -> None:
    with make_client(
        tmp_path,
        {"embedding": {"failure": {"category": "network_timeout"}}},
    ) as client:
        user = register(client, "t10-failure-isolation@example.com")
        headers = bearer(str(user["access_token"]))
        created = create_note(client, headers, "失败仍可用", "keyword-is-still-available")

        drain(client, headers)
        failed = client.get(f"/api/v1/notes/{created['id']}", headers=headers).json()
        assert failed["body"] == "keyword-is-still-available"
        assert get_index(client, headers, str(created["id"]))["status"] == "failed"
        search = client.get(
            "/api/v1/notes", headers=headers, params={"q": "keyword-is-still-available"}
        )
        assert search.status_code == 200
        assert [item["id"] for item in search.json()["items"]] == [created["id"]]


def test_unconfigured_real_embedding_leaves_note_available_but_marks_index_unavailable(
    tmp_path: Path,
) -> None:
    with make_client(tmp_path, {}, ai_runtime_mode="real") as client:
        user = register(client, "t10-unconfigured@example.com")
        headers = bearer(str(user["access_token"]))
        created = create_note(client, headers, "没有 Embedding", "基础笔记仍然可用")

        drain(client, headers)
        detail = client.get(f"/api/v1/notes/{created['id']}", headers=headers).json()
        assert detail["body"] == "基础笔记仍然可用"
        index = get_index(client, headers, str(created["id"]))
        assert index["status"] == "unavailable"
        assert index["failure"]["category"] == "not_configured"


def test_embedding_configuration_change_invalidates_ready_indexes(tmp_path: Path) -> None:
    with make_client(
        tmp_path,
        {"embedding": EmbeddingSuccess(vector=(0.1, 0.2), dimension=2)},
    ) as client:
        user = register(client, "t10-config-change@example.com")
        headers = bearer(str(user["access_token"]))
        configure_embedding(client, headers, model="model-a", dimension=2)
        created = create_note(client, headers, "配置变更", "索引需要重建")
        drain(client, headers)
        assert (
            get_index(client, headers, str(created["id"]))["status"]
            == "ready"
        )

        configure_embedding(client, headers, model="model-b", dimension=2)
        invalid = get_index(client, headers, str(created["id"]))
        assert invalid["status"] == "invalid"
        assert invalid["chunk_count"] == 0


def test_deleting_formal_note_removes_its_semantic_index(tmp_path: Path) -> None:
    with make_client(
        tmp_path,
        {"embedding": EmbeddingSuccess(vector=(0.1, 0.2), dimension=2)},
    ) as client:
        user = register(client, "t10-delete-index@example.com")
        headers = bearer(str(user["access_token"]))
        created = create_note(client, headers, "删除索引", "连同索引一起删除")
        drain(client, headers)
        assert client.delete(f"/api/v1/notes/{created['id']}", headers=headers).status_code == 204
        assert client.get(f"/api/v1/notes/{created['id']}", headers=headers).status_code == 404
