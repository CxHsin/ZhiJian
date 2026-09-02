from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.ai import AIFailure, AIResult, EmbeddingSuccess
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


def settings(tmp_path: Path, *, ai_runtime_mode: str = "real") -> Settings:
    return Settings(
        app_env="test",
        ai_runtime_mode=ai_runtime_mode,
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )


def create_note(client: TestClient, headers: dict[str, str], title: str, body: str, **extra):
    response = client.post(
        "/api/v1/notes",
        headers=headers,
        json={"title": title, "body": body, **extra},
    )
    assert response.status_code == 201
    return response.json()


class CapturingLLM:
    capability = "llm"
    mode = "real"
    deterministic = False

    def __init__(self, result: AIResult):
        self.result = result
        self.requests: list[dict[str, object]] = []

    def invoke_with_timeout(self, request: dict[str, object], _timeout: float) -> AIResult:
        self.requests.append(request)
        return self.result


class SequenceEmbedding:
    capability = "embedding"
    mode = "real"
    deterministic = False

    def __init__(self, results: list[AIResult]):
        self.results = results
        self.requests: list[dict[str, object]] = []

    def invoke_with_timeout(self, request: dict[str, object], _timeout: float) -> AIResult:
        self.requests.append(request)
        return self.results.pop(0)


def configure_llm(client: TestClient, headers: dict[str, str]) -> None:
    response = client.put(
        "/api/v1/ai-configurations/llm",
        headers=headers,
        json={
            "service_type": "openai_compatible",
            "endpoint": "https://example.test/v1",
            "api_key": "test-secret",
            "model": "test-model",
        },
    )
    assert response.status_code == 200


def test_sessions_and_messages_are_isolated_and_filters_limit_evidence(tmp_path: Path) -> None:
    llm = CapturingLLM(AIResult.success("llm", {"text": "答案"}, deterministic=False))
    app = create_app(settings(tmp_path), real_adapters={"llm": llm})
    with TestClient(app) as client:
        alice = register(client, "t12-alice@example.com")
        bob = register(client, "t12-bob@example.com")
        alice_headers = bearer(str(alice["access_token"]))
        bob_headers = bearer(str(bob["access_token"]))
        category = client.post(
            "/api/v1/categories", headers=alice_headers, json={"name": "项目"}
        ).json()
        create_note(
            client, alice_headers, "允许笔记", "alpha evidence", category_id=category["id"]
        )
        create_note(client, alice_headers, "排除笔记", "alpha evidence")
        create_note(client, bob_headers, "他人笔记", "alpha evidence")
        configure_llm(client, alice_headers)

        created = client.post(
            "/api/v1/note-search-sessions",
            headers=alice_headers,
            json={"title": "项目问答", "category_id": category["id"]},
        )
        assert created.status_code == 201
        session_id = created.json()["id"]
        assert client.get(
            f"/api/v1/note-search-sessions/{session_id}", headers=bob_headers
        ).status_code == 404
        answer = client.post(
            f"/api/v1/note-search-sessions/{session_id}/messages",
            headers=alice_headers,
            json={"question": "alpha"},
        )

        assert answer.status_code == 200
        body = answer.json()
        assert body["assistant_message"]["content"] == "答案"
        assert [item["title"] for item in body["assistant_message"]["citations"]] == ["允许笔记"]
        assert len(body["messages"]) == 2
        assert body["messages"][0]["role"] == "user"
        assert body["messages"][1]["role"] == "assistant"
        assert llm.requests[0]["question"] == "alpha"
        assert [item["title"] for item in llm.requests[0]["evidence"]] == ["允许笔记"]
        assert "他人笔记" not in answer.text


def test_follow_up_sends_only_allowed_session_context_and_note_evidence(tmp_path: Path) -> None:
    llm = CapturingLLM(AIResult.success("llm", {"text": "继续回答"}, deterministic=False))
    app = create_app(settings(tmp_path), real_adapters={"llm": llm})
    with TestClient(app) as client:
        user = register(client, "t12-follow-up@example.com")
        headers = bearer(str(user["access_token"]))
        create_note(client, headers, "上下文笔记", "alpha evidence")
        configure_llm(client, headers)
        session = client.post("/api/v1/note-search-sessions", headers=headers, json={}).json()
        path = f"/api/v1/note-search-sessions/{session['id']}/messages"
        assert client.post(path, headers=headers, json={"question": "alpha"}).status_code == 200
        response = client.post(path, headers=headers, json={"question": "alpha"})

        assert response.status_code == 200
        assert len(llm.requests) == 2
        assert llm.requests[1]["question"] == "alpha"
        assert llm.requests[1]["session_context"] == [
            {"role": "user", "content": "alpha"},
            {"role": "assistant", "content": "继续回答"},
        ]


def test_insufficient_evidence_refuses_without_calling_llm(tmp_path: Path) -> None:
    llm = CapturingLLM(AIResult.success("llm", {"text": "不应出现"}, deterministic=False))
    app = create_app(settings(tmp_path), real_adapters={"llm": llm})
    with TestClient(app) as client:
        user = register(client, "t12-refuse@example.com")
        headers = bearer(str(user["access_token"]))
        create_note(client, headers, "已有笔记", "只包含 alpha")
        configure_llm(client, headers)
        session = client.post("/api/v1/note-search-sessions", headers=headers, json={}).json()
        response = client.post(
            f"/api/v1/note-search-sessions/{session['id']}/messages",
            headers=headers,
            json={"question": "不存在的事实"},
        )

        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == "当前笔记不足以回答"
        assert response.json()["assistant_message"]["citations"] == []
        assert llm.requests == []


def test_low_similarity_is_insufficient_evidence_and_skips_llm(tmp_path: Path) -> None:
    embedding = SequenceEmbedding(
        [
            AIResult.success(
                "embedding",
                EmbeddingSuccess(vector=(1.0, 0.0), dimension=2).to_payload(),
                deterministic=False,
            ),
            AIResult.success(
                "embedding",
                EmbeddingSuccess(vector=(0.0, 1.0), dimension=2).to_payload(),
                deterministic=False,
            ),
        ]
    )
    llm = CapturingLLM(AIResult.success("llm", {"text": "不应出现"}, deterministic=False))
    app = create_app(settings(tmp_path), real_adapters={"embedding": embedding, "llm": llm})
    with TestClient(app) as client:
        user = register(client, "t12-low-similarity@example.com")
        headers = bearer(str(user["access_token"]))
        create_note(client, headers, "无关笔记", "内容与问题无关")
        configure_embedding = client.put(
            "/api/v1/ai-configurations/embedding",
            headers=headers,
            json={
                "service_type": "openai_compatible",
                "endpoint": "https://example.test/v1",
                "api_key": "embedding-secret",
                "model": "embedding-model",
                "dimension": 2,
            },
        )
        assert configure_embedding.status_code == 200
        client.post("/api/v1/test/semantic-index/drain", headers=headers)
        configure_llm(client, headers)
        session = client.post("/api/v1/note-search-sessions", headers=headers, json={}).json()

        response = client.post(
            f"/api/v1/note-search-sessions/{session['id']}/messages",
            headers=headers,
            json={"question": "完全无关的问题"},
        )

        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == "当前笔记不足以回答"
        assert response.json()["assistant_message"]["citations"] == []
        assert llm.requests == []


def test_llm_failure_is_safe_and_does_not_return_fake_answer(tmp_path: Path) -> None:
    llm = CapturingLLM(
        AIResult.failed(
            "llm",
            AIFailure("authentication", "raw provider details", retryable=False),
            deterministic=False,
        )
    )
    app = create_app(settings(tmp_path), real_adapters={"llm": llm})
    with TestClient(app) as client:
        user = register(client, "t12-failure@example.com")
        headers = bearer(str(user["access_token"]))
        create_note(client, headers, "失败依据", "alpha evidence")
        configure_llm(client, headers)
        session = client.post("/api/v1/note-search-sessions", headers=headers, json={}).json()
        response = client.post(
            f"/api/v1/note-search-sessions/{session['id']}/messages",
            headers=headers,
            json={"question": "alpha"},
        )

        assert response.status_code == 200
        assistant = response.json()["assistant_message"]
        assert assistant["content"] is None
        assert assistant["error"] == {
            "service": "大模型服务",
            "category": "authentication",
            "recovery_direction": "检查 API Key 和服务权限后重试",
        }
        assert "raw provider details" not in response.text
