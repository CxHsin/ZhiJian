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
        create_note(client, alice_headers, "允许笔记", "alpha evidence", category_id=category["id"])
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
        assert (
            client.get(
                f"/api/v1/note-search-sessions/{session_id}", headers=bob_headers
            ).status_code
            == 404
        )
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


def test_insufficient_evidence_uses_model_knowledge(tmp_path: Path) -> None:
    llm = CapturingLLM(AIResult.success("llm", {"text": "模型补充回答"}, deterministic=False))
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
        assert response.json()["assistant_message"]["content"] == "模型补充回答"
        assert response.json()["assistant_message"]["citations"] == []
        assert len(llm.requests) == 1
        assert llm.requests[0]["evidence"] == []


def test_low_similarity_falls_back_without_citations(tmp_path: Path) -> None:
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
    llm = CapturingLLM(AIResult.success("llm", {"text": "模型补充回答"}, deterministic=False))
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
        assert response.json()["assistant_message"]["content"] == "模型补充回答"
        assert response.json()["assistant_message"]["citations"] == []
        assert len(llm.requests) == 1
        assert llm.requests[0]["evidence"] == []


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


def test_empty_notebook_chat_and_session_management(tmp_path: Path) -> None:
    llm = CapturingLLM(AIResult.success("llm", {"text": "你好！"}, deterministic=False))
    with TestClient(create_app(settings(tmp_path), real_adapters={"llm": llm})) as client:
        alice = bearer(str(register(client, "manage-alice@example.com")["access_token"]))
        bob = bearer(str(register(client, "manage-bob@example.com")["access_token"]))
        configure_llm(client, alice)
        session = client.post("/api/v1/note-search-sessions", headers=alice, json={}).json()
        path = f"/api/v1/note-search-sessions/{session['id']}"
        response = client.post(path + "/messages", headers=alice, json={"question": "你好"})
        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == "你好！"
        assert response.json()["assistant_message"]["citations"] == []
        assert response.json()["session"]["title"] == "你好"
        assert client.patch(path, headers=bob, json={"title": "越权"}).status_code == 404
        assert client.delete(path, headers=bob).status_code == 404
        assert (
            client.patch(path, headers=alice, json={"title": "我的聊天"}).json()["title"]
            == "我的聊天"
        )
        client.post(path + "/messages", headers=alice, json={"question": "继续"})
        assert client.get(path, headers=alice).json()["title"] == "我的聊天"
        note = create_note(client, alice, "保留笔记", "独立内容")
        assert client.delete(path, headers=alice).status_code == 204
        assert client.get(path, headers=alice).status_code == 404
        assert client.get("/api/v1/notes", headers=alice).json()["items"][0]["id"] == note["id"]


def test_chat_image_text_is_owner_checked_and_kept_for_follow_up(tmp_path: Path) -> None:
    import base64

    class CapturingOCR(CapturingLLM):
        capability = "ocr"

    llm = CapturingLLM(AIResult.success("llm", {"text": "图片中有 OCR 123"}, deterministic=False))
    ocr = CapturingOCR(AIResult.success("ocr", {"text": "OCR 123"}, deterministic=False))
    with TestClient(
        create_app(settings(tmp_path), real_adapters={"llm": llm, "ocr": ocr})
    ) as client:
        alice = bearer(str(register(client, "image-alice@example.com")["access_token"]))
        bob = bearer(str(register(client, "image-bob@example.com")["access_token"]))
        configure_llm(client, alice)
        assert (
            client.put(
                "/api/v1/ai-configurations/ocr",
                headers=alice,
                json={
                    "service_type": "json",
                    "endpoint": "https://example.test/ocr",
                    "api_key": "test-key",
                },
            ).status_code
            == 200
        )
        image = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        draft = client.post(
            "/api/v1/note-drafts", headers=alice, files={"file": ("scan.png", image, "image/png")}
        ).json()
        session = client.post("/api/v1/note-search-sessions", headers=alice, json={}).json()
        path = f"/api/v1/note-search-sessions/{session['id']}/messages"
        response = client.post(
            path, headers=alice, json={"question": "图片写了什么", "image_draft_ids": [draft["id"]]}
        )
        assert response.status_code == 200
        assert "OCR 123" in llm.requests[-1]["question"]
        assert response.json()["user_message"]["attachments"][0]["filename"] == "scan.png"
        client.post(path, headers=alice, json={"question": "继续解释"})
        assert "OCR 123" in llm.requests[-1]["session_context"][0]["content"]
        other = client.post("/api/v1/note-search-sessions", headers=bob, json={}).json()
        assert (
            client.post(
                f"/api/v1/note-search-sessions/{other['id']}/messages",
                headers=bob,
                json={"question": "查看", "image_draft_ids": [draft["id"]]},
            ).status_code
            == 404
        )
        assert client.get("/api/v1/notes", headers=alice).json()["items"] == []


def test_model_can_read_and_update_owned_notes(tmp_path):
    import json

    class ToolLLM:
        capability = "llm"
        mode = "real"
        deterministic = False
        note_id = None
        seen = []

        def invoke_with_timeout(self, request, timeout_seconds):
            self.seen.append(request)
            messages = request.get("tool_messages", [])
            if not messages:
                name, args = "list_notes", {}
            elif len(messages) == 2:
                listing = json.loads(messages[-1]["content"])
                assert listing["total"] == 1
                self.note_id = listing["items"][0]["id"]
                name, args = "read_note", {"note_id": self.note_id}
            elif len(messages) == 4:
                note = json.loads(messages[-1]["content"])
                name, args = (
                    "update_note",
                    {
                        "note_id": self.note_id,
                        "title": note["title"],
                        "body": note["body"] + " Added.",
                        "expected_updated_at": note["updated_at"],
                    },
                )
            else:
                assert json.loads(messages[-1]["content"])["saved"]
                return AIResult.success("llm", {"text": "Updated the note."}, deterministic=False)
            return AIResult.success(
                "llm",
                {
                    "text": "",
                    "tool_calls": [
                        {
                            "id": "call_" + str(len(messages)),
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    ],
                },
                deterministic=False,
            )

    llm = ToolLLM()
    app = create_app(settings=settings(tmp_path), real_adapters={"llm": llm})
    with TestClient(app) as client:
        owner = bearer(str(register(client, "tool-owner@example.com")["access_token"]))
        other = bearer(str(register(client, "tool-other@example.com")["access_token"]))
        configure_llm(client, owner)
        note = create_note(client, owner, "My note", "Original.")
        create_note(client, other, "Private", "Secret.")
        session = client.post(
            "/api/v1/note-search-sessions", headers=owner, json={"title": "Tools"}
        ).json()
        response = client.post(
            f"/api/v1/note-search-sessions/{session['id']}/messages",
            headers=owner,
            json={"question": "Add Added to my note."},
        )
        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == "Updated the note.", (
            response.json()
        )
        assert len(response.json()["assistant_message"]["tool_events"]) == 3
        stored = client.get(f"/api/v1/notes/{note['id']}", headers=owner).json()
        assert stored["body"] == "Original. Added."
        assert "tools" in llm.seen[0] and "knowledge_context" in llm.seen[0]


def test_note_tools_reject_foreign_and_unread_updates(client):
    from app.note_tools import NoteTools

    owner_data = register(client, "tool-isolation@example.com")
    other_data = register(client, "tool-foreign@example.com")
    owner = bearer(str(owner_data["access_token"]))
    other = bearer(str(other_data["access_token"]))
    note = create_note(client, owner, "Owned", "Keep")
    foreign = create_note(client, other, "Foreign", "Secret")
    user = client.app.state.auth_store.resolve(str(owner_data["access_token"]))
    tools = NoteTools(client.app, user, lambda **kwargs: None)
    assert "error" in tools.execute("read_note", {"note_id": foreign["id"]})
    args = {
        "note_id": note["id"],
        "title": "Owned",
        "body": "Changed",
        "expected_updated_at": note["updated_at"],
    }
    assert "error" in tools.execute("update_note", args)
    tools.execute("read_note", {"note_id": note["id"]})
    client.put(
        f"/api/v1/notes/{note['id']}", headers=owner, json={"title": "Owned", "body": "Newer"}
    )
    assert "error" in tools.execute("update_note", args)
    assert client.get(f"/api/v1/notes/{note['id']}", headers=owner).json()["body"] == "Newer"


def test_tool_calls_survive_provider_protocol():
    import json

    from app.ai import _parse_provider_result

    calls = [
        {"id": "one", "type": "function", "function": {"name": "list_notes", "arguments": "{}"}}
    ]
    result = _parse_provider_result(
        "llm",
        json.dumps({"choices": [{"message": {"content": None, "tool_calls": calls}}]}).encode(),
        expected_dimension=None,
    )
    assert result.payload["tool_calls"] == calls


def test_note_tools_create_and_search(client):
    from app.note_tools import NoteTools

    data = register(client, "tool-create@example.com")
    user = client.app.state.auth_store.resolve(str(data["access_token"]))
    tools = NoteTools(client.app, user, lambda **kwargs: None)
    created = tools.execute("create_note", {"title": "Tool created", "body": "Unique search text"})
    assert created["saved"]
    found = tools.execute("search_notes", {"query": "unique"})
    assert found["total"] == 1 and found["items"][0]["id"] == created["id"]
    assert "error" in tools.execute("delete_note", {"note_id": created["id"]})


def test_chat_stream_events_and_persistence(client):
    import json

    headers = bearer(str(register(client, "stream@example.com")["access_token"]))
    session = client.post(
        "/api/v1/note-search-sessions", headers=headers, json={"title": "Stream"}
    ).json()
    path = f"/api/v1/note-search-sessions/{session['id']}"
    result = client.post(path + "/stream", headers=headers, json={"question": "Hello"})
    assert result.status_code == 200
    assert result.headers["x-accel-buffering"] == "no"
    assert "event: status" in result.text and "event: done" in result.text
    frames = result.text.split("\n\n")
    final = next(frame for frame in frames if frame.startswith("event: done"))
    data = json.loads(final.split("data: ", 1)[1])
    assert len(data["messages"]) == 2
    assert client.get(path, headers=headers).json()["messages"] == data["messages"]
    assert client.post(path + "/stream", json={"question": "Hello"}).status_code == 401
