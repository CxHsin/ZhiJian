from __future__ import annotations

from fastapi.testclient import TestClient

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


def create_note(
    client: TestClient,
    headers: dict[str, str],
    title: str,
    body: str,
    **assignments: object,
) -> dict[str, object]:
    response = client.post(
        "/api/v1/notes",
        headers=headers,
        json={"title": title, "body": body, **assignments},
    )
    assert response.status_code == 201
    return response.json()


def test_search_uses_only_owned_formal_note_bodies_and_returns_explainable_evidence(
    client: TestClient,
) -> None:
    alice = register(client, "t09-search-alice@example.com")
    bob = register(client, "t09-search-bob@example.com")
    alice_headers = bearer(str(alice["access_token"]))
    bob_headers = bearer(str(bob["access_token"]))
    category = client.post(
        "/api/v1/categories", headers=alice_headers, json={"name": "检索分类"}
    ).json()
    tag = client.post(
        "/api/v1/tags", headers=alice_headers, json={"name": "检索标签"}
    ).json()

    high_match = create_note(
        client,
        alice_headers,
        "旧的高相关笔记",
        "wayfinder target 说明；target 的正文证据再次出现。",
        category_id=category["id"],
        tag_ids=[tag["id"]],
    )
    low_match = create_note(
        client,
        alice_headers,
        "较新的低相关笔记",
        "只有一次 target。",
    )
    title_only = create_note(
        client,
        alice_headers,
        "target 只在标题中",
        "正文没有检索词。",
    )
    draft = client.post(
        "/api/v1/note-drafts",
        headers=alice_headers,
        files={"file": ("target.png", PNG, "image/png")},
    )
    assert draft.status_code == 201
    edited_draft = client.put(
        f"/api/v1/note-drafts/{draft.json()['id']}",
        headers=alice_headers,
        json={"body": "target 仍然只是待校对内容。"},
    )
    assert edited_draft.status_code == 200

    bob_note = create_note(client, bob_headers, "Bob 的 target", "target 属于另一个用户。")

    response = client.get("/api/v1/notes", headers=alice_headers, params={"q": "target"})

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["id"] for item in items] == [high_match["id"], low_match["id"]]
    assert title_only["id"] not in {item["id"] for item in items}
    assert bob_note["id"] not in {item["id"] for item in items}
    assert all("score" not in item and "similarity" not in item for item in items)
    assert items[0]["evidence"] == [
        {
            "title": "旧的高相关笔记",
            "snippet": "wayfinder target 说明；target 的正文证据再次出现。",
        }
    ]
    assert items[0]["match"] == {
        "source": "keyword",
        "explanation": "正文包含关键词“target”，匹配 2 次",
    }
    assert items[0]["category"] == {"id": category["id"], "name": "检索分类"}
    assert items[0]["tags"] == [{"id": tag["id"], "name": "检索标签"}]
    detail = client.get(f"/api/v1/notes/{high_match['id']}", headers=alice_headers)
    assert detail.status_code == 200
    assert detail.json()["title"] == high_match["title"]
    assert detail.json()["body"] == high_match["body"]


def test_search_filters_require_all_tags_and_combine_category_with_and_semantics(
    client: TestClient,
) -> None:
    user = register(client, "t09-filter-combinations@example.com")
    headers = bearer(str(user["access_token"]))
    category_a = client.post("/api/v1/categories", headers=headers, json={"name": "项目"}).json()
    category_b = client.post("/api/v1/categories", headers=headers, json={"name": "阅读"}).json()
    tag_a = client.post("/api/v1/tags", headers=headers, json={"name": "重要"}).json()
    tag_b = client.post("/api/v1/tags", headers=headers, json={"name": "复习"}).json()

    both_in_a = create_note(
        client,
        headers,
        "A-双标签",
        "filter target one",
        category_id=category_a["id"],
        tag_ids=[tag_a["id"], tag_b["id"]],
    )
    only_a_in_a = create_note(
        client,
        headers,
        "A-单标签",
        "filter target two",
        category_id=category_a["id"],
        tag_ids=[tag_a["id"]],
    )
    both_in_b = create_note(
        client,
        headers,
        "B-双标签",
        "filter target three",
        category_id=category_b["id"],
        tag_ids=[tag_a["id"], tag_b["id"]],
    )
    uncategorized = create_note(client, headers, "未分类", "filter target four", tag_ids=[])

    filtered = client.get(
        "/api/v1/notes",
        headers=headers,
        params=[
            ("category_id", category_a["id"]),
            ("tag_ids", tag_a["id"]),
            ("tag_ids", tag_b["id"]),
        ],
    )
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()["items"]] == [both_in_a["id"]]

    category_only = client.get(
        "/api/v1/notes", headers=headers, params={"category_id": category_a["id"]}
    )
    assert [item["id"] for item in category_only.json()["items"]] == [
        only_a_in_a["id"],
        both_in_a["id"],
    ]

    all_categories = client.get(
        "/api/v1/notes",
        headers=headers,
        params=[("tag_ids", tag_a["id"]), ("tag_ids", tag_b["id"])],
    )
    assert [item["id"] for item in all_categories.json()["items"]] == [
        both_in_b["id"],
        both_in_a["id"],
    ]
    assert uncategorized["id"] not in [item["id"] for item in all_categories.json()["items"]]


def test_formal_note_browsing_is_updated_descending_and_keyword_results_ignore_recency(
    client: TestClient,
) -> None:
    user = register(client, "t09-sort@example.com")
    headers = bearer(str(user["access_token"]))
    first = create_note(client, headers, "先创建", "没有关键词。")
    second = create_note(client, headers, "后创建", "target 出现一次。")

    normal = client.get("/api/v1/notes", headers=headers)
    assert [item["id"] for item in normal.json()["items"]] == [second["id"], first["id"]]

    response = client.get("/api/v1/notes", headers=headers, params={"q": "target"})
    assert [item["id"] for item in response.json()["items"]] == [second["id"]]
