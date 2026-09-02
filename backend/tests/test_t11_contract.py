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
    client: TestClient,
    headers: dict[str, str],
    title: str,
    body: str,
    **extra: object,
) -> dict[str, object]:
    response = client.post(
        "/api/v1/notes",
        headers=headers,
        json={"title": title, "body": body, **extra},
    )
    assert response.status_code == 201
    return response.json()


def test_ready_index_enables_semantic_and_hybrid_results_without_raw_scores(
    tmp_path: Path,
) -> None:
    with make_client(
        tmp_path,
        {"embedding": EmbeddingSuccess(vector=(1.0, 0.0), dimension=2)},
    ) as client:
        user = register(client, "t11-hybrid@example.com")
        headers = bearer(str(user["access_token"]))
        keyword_note = create_note(client, headers, "关键词笔记", "alpha keyword evidence")
        semantic_note = create_note(client, headers, "语义笔记", "conceptual evidence")
        client.post("/api/v1/test/semantic-index/drain", headers=headers)

        response = client.get(
            "/api/v1/notes", headers=headers, params={"q": "alpha"}
        )

        assert response.status_code == 200
        assert response.json()["retrieval"] == {
            "mode": "hybrid",
            "degraded": False,
            "incomplete": False,
            "message": None,
        }
        items = response.json()["items"]
        assert {item["id"] for item in items} == {keyword_note["id"], semantic_note["id"]}
        keyword_item = next(item for item in items if item["id"] == keyword_note["id"])
        semantic_item = next(item for item in items if item["id"] == semantic_note["id"])
        assert keyword_item["match"]["source"] == "hybrid"
        assert semantic_item["match"]["source"] == "semantic"
        assert len(keyword_item["evidence"]) == 2
        assert all("score" not in item and "similarity" not in item for item in items)
        assert all(
            evidence["title"] in {"关键词笔记", "语义笔记"}
            for item in items
            for evidence in item["evidence"]
        )


def test_pending_index_degrades_to_keyword_search_and_marks_incomplete(
    tmp_path: Path,
) -> None:
    with make_client(
        tmp_path,
        {"embedding": EmbeddingSuccess(vector=(1.0, 0.0), dimension=2)},
    ) as client:
        user = register(client, "t11-pending@example.com")
        headers = bearer(str(user["access_token"]))
        note = create_note(client, headers, "待处理笔记", "alpha only keyword")

        response = client.get("/api/v1/notes", headers=headers, params={"q": "alpha"})

        assert response.status_code == 200
        assert response.json()["retrieval"]["mode"] == "keyword"
        assert response.json()["retrieval"]["degraded"] is True
        assert response.json()["retrieval"]["incomplete"] is True
        assert "尚未就绪" in response.json()["retrieval"]["message"]
        assert response.json()["items"][0]["id"] == note["id"]
        assert response.json()["items"][0]["match"]["source"] == "keyword"


def test_embedding_failure_degrades_without_using_failed_index(tmp_path: Path) -> None:
    with make_client(
        tmp_path,
        {"embedding": {"failure": {"category": "network_timeout"}}},
    ) as client:
        user = register(client, "t11-failed@example.com")
        headers = bearer(str(user["access_token"]))
        note = create_note(client, headers, "失败索引笔记", "alpha remains searchable")
        client.post("/api/v1/test/semantic-index/drain", headers=headers)

        response = client.get("/api/v1/notes", headers=headers, params={"q": "alpha"})

        assert response.status_code == 200
        assert response.json()["retrieval"]["mode"] == "keyword"
        assert response.json()["retrieval"]["degraded"] is True
        assert "失败" in response.json()["retrieval"]["message"]
        assert response.json()["items"][0]["id"] == note["id"]
        assert response.json()["items"][0]["match"]["source"] == "keyword"


def test_mixed_index_states_fall_back_for_all_filtered_notes(tmp_path: Path) -> None:
    with make_client(
        tmp_path,
        {"embedding": EmbeddingSuccess(vector=(1.0, 0.0), dimension=2)},
    ) as client:
        user = register(client, "t11-mixed-state@example.com")
        headers = bearer(str(user["access_token"]))
        ready = create_note(client, headers, "已就绪语义笔记", "conceptual evidence")
        client.post("/api/v1/test/semantic-index/drain", headers=headers)
        pending = create_note(client, headers, "待处理关键词笔记", "alpha keyword evidence")

        response = client.get("/api/v1/notes", headers=headers, params={"q": "alpha"})

        assert response.status_code == 200
        assert response.json()["retrieval"]["mode"] == "keyword"
        assert response.json()["retrieval"]["incomplete"] is True
        assert [item["id"] for item in response.json()["items"]] == [pending["id"]]
        assert ready["id"] not in response.text


def test_invalid_index_is_not_used_for_semantic_results(tmp_path: Path) -> None:
    with make_client(
        tmp_path,
        {"embedding": EmbeddingSuccess(vector=(1.0, 0.0), dimension=2)},
    ) as client:
        user = register(client, "t11-invalid-state@example.com")
        headers = bearer(str(user["access_token"]))
        note = create_note(client, headers, "需要重建", "conceptual evidence")
        client.post("/api/v1/test/semantic-index/drain", headers=headers)
        configure = client.put(
            "/api/v1/ai-configurations/embedding",
            headers=headers,
            json={
                "service_type": "openai_compatible",
                "endpoint": "https://example.test/v1",
                "api_key": "test-secret",
                "model": "new-model",
                "dimension": 2,
            },
        )
        assert configure.status_code == 200

        response = client.get("/api/v1/notes", headers=headers, params={"q": "query"})

        assert response.status_code == 200
        assert response.json()["retrieval"]["mode"] == "keyword"
        assert response.json()["retrieval"]["incomplete"] is True
        assert response.json()["retrieval"]["message"]
        assert response.json()["items"] == []
        assert note["id"] not in response.text


def test_unconfigured_embedding_degrades_to_keyword_search(tmp_path: Path) -> None:
    with make_client(tmp_path, {}, ai_runtime_mode="real") as client:
        user = register(client, "t11-unconfigured@example.com")
        headers = bearer(str(user["access_token"]))
        note = create_note(client, headers, "无语义配置", "alpha keyword evidence")
        client.post("/api/v1/test/semantic-index/drain", headers=headers)

        response = client.get("/api/v1/notes", headers=headers, params={"q": "alpha"})

        assert response.status_code == 200
        assert response.json()["retrieval"]["mode"] == "keyword"
        assert response.json()["retrieval"]["incomplete"] is True
        assert "未配置" in response.json()["retrieval"]["message"]
        assert response.json()["items"][0]["id"] == note["id"]


def test_filters_and_user_ownership_apply_to_semantic_candidates(tmp_path: Path) -> None:
    with make_client(
        tmp_path,
        {"embedding": EmbeddingSuccess(vector=(1.0, 0.0), dimension=2)},
    ) as client:
        alice = register(client, "t11-alice@example.com")
        bob = register(client, "t11-bob@example.com")
        alice_headers = bearer(str(alice["access_token"]))
        bob_headers = bearer(str(bob["access_token"]))
        category = client.post(
            "/api/v1/categories", headers=alice_headers, json={"name": "项目"}
        ).json()
        tag = client.post(
            "/api/v1/tags", headers=alice_headers, json={"name": "重要"}
        ).json()
        included = create_note(
            client,
            alice_headers,
            "包含笔记",
            "only semantic evidence",
            category_id=category["id"],
            tag_ids=[tag["id"]],
        )
        excluded = create_note(
            client,
            alice_headers,
            "排除笔记",
            "only semantic evidence",
        )
        other_user = create_note(client, bob_headers, "其他用户", "only semantic evidence")
        client.post("/api/v1/test/semantic-index/drain", headers=alice_headers)
        client.post("/api/v1/test/semantic-index/drain", headers=bob_headers)

        response = client.get(
            "/api/v1/notes",
            headers=alice_headers,
            params={
                "q": "query with no exact keyword",
                "category_id": category["id"],
                "tag_ids": tag["id"],
            },
        )

        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [included["id"]]
        assert response.json()["retrieval"]["mode"] == "semantic"
        assert response.json()["items"][0]["match"]["source"] == "semantic"
        assert excluded["id"] not in response.text
        assert other_user["id"] not in response.text
