from __future__ import annotations

from uuid import UUID

from fastapi.testclient import TestClient


def register(client: TestClient, email: str) -> dict[str, object]:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery staple"},
    )
    assert response.status_code == 201
    return response.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def note_payload(
    title: str = "分类标签验收笔记",
    body: str = "删除分类或标签后仍应保留的正式正文。",
    **assignments: object,
) -> dict[str, object]:
    return {"title": title, "body": body, **assignments}


def test_user_can_manage_one_category_and_multiple_normalized_tags_on_a_note(
    client: TestClient,
) -> None:
    user = register(client, "t08-categories-tags@example.com")
    headers = bearer(str(user["access_token"]))

    category = client.post("/api/v1/categories", headers=headers, json={"name": "  项目  "})
    first_tag = client.post("/api/v1/tags", headers=headers, json={"name": "  重要  "})
    second_tag = client.post("/api/v1/tags", headers=headers, json={"name": "复习"})

    assert category.status_code == 201
    assert category.json()["name"] == "项目"
    assert first_tag.status_code == 201
    assert first_tag.json()["name"] == "重要"
    assert second_tag.status_code == 201

    duplicate_tag = client.post("/api/v1/tags", headers=headers, json={"name": "重要  "})
    assert duplicate_tag.status_code == 409
    assert duplicate_tag.json() == {
        "error": {
            "code": "TAG_NAME_ALREADY_EXISTS",
            "message": "a tag with this name already exists",
        }
    }

    created = client.post(
        "/api/v1/notes",
        headers=headers,
        json=note_payload(
            category_id=category.json()["id"],
            tag_ids=[first_tag.json()["id"], second_tag.json()["id"]],
        ),
    )
    assert created.status_code == 201
    assert created.json()["category"] == {
        "id": category.json()["id"],
        "name": "项目",
    }
    assert created.json()["tags"] == [
        {"id": first_tag.json()["id"], "name": "重要"},
        {"id": second_tag.json()["id"], "name": "复习"},
    ]

    renamed_category = client.put(
        f"/api/v1/categories/{category.json()['id']}",
        headers=headers,
        json={"name": "  已归档 "},
    )
    assert renamed_category.status_code == 200
    assert renamed_category.json()["name"] == "已归档"
    renamed_category_note = client.get(
        f"/api/v1/notes/{created.json()['id']}", headers=headers
    )
    assert renamed_category_note.json()["category"] == {
        "id": category.json()["id"],
        "name": "已归档",
    }

    removed_category = client.put(
        f"/api/v1/notes/{created.json()['id']}",
        headers=headers,
        json=note_payload(category_id=None, tag_ids=[second_tag.json()["id"]]),
    )
    assert removed_category.status_code == 200
    assert removed_category.json()["category"] is None
    assert removed_category.json()["tags"] == [
        {"id": second_tag.json()["id"], "name": "复习"}
    ]

    preserved_assignments = client.put(
        f"/api/v1/notes/{created.json()['id']}",
        headers=headers,
        json=note_payload(title="只修改正文"),
    )
    assert preserved_assignments.status_code == 200
    assert preserved_assignments.json()["category"] is None
    assert preserved_assignments.json()["tags"] == [
        {"id": second_tag.json()["id"], "name": "复习"}
    ]

    renamed_tag = client.put(
        f"/api/v1/tags/{second_tag.json()['id']}",
        headers=headers,
        json={"name": "  回顾  "},
    )
    assert renamed_tag.status_code == 200
    assert renamed_tag.json()["name"] == "回顾"
    renamed_note = client.get(f"/api/v1/notes/{created.json()['id']}", headers=headers)
    assert renamed_note.status_code == 200
    assert renamed_note.json()["title"] == "只修改正文"
    assert renamed_note.json()["body"] == "删除分类或标签后仍应保留的正式正文。"
    assert renamed_note.json()["tags"] == [{"id": second_tag.json()["id"], "name": "回顾"}]


def test_deleting_category_uncategorizes_notes_and_deleting_tag_keeps_note_complete(
    client: TestClient,
) -> None:
    user = register(client, "t08-delete-category-tag@example.com")
    headers = bearer(str(user["access_token"]))
    category = client.post(
        "/api/v1/categories", headers=headers, json={"name": "待删除分类"}
    ).json()
    tag = client.post("/api/v1/tags", headers=headers, json={"name": "待删除标签"}).json()
    created = client.post(
        "/api/v1/notes",
        headers=headers,
        json=note_payload(category_id=category["id"], tag_ids=[tag["id"]]),
    ).json()

    assert client.delete(f"/api/v1/categories/{category['id']}", headers=headers).status_code == 204
    after_category_delete = client.get(
        f"/api/v1/notes/{created['id']}", headers=headers
    )
    assert after_category_delete.status_code == 200
    assert after_category_delete.json()["category"] is None
    assert after_category_delete.json()["title"] == created["title"]
    assert after_category_delete.json()["body"] == created["body"]
    assert after_category_delete.json()["tags"] == [{"id": tag["id"], "name": "待删除标签"}]

    assert client.delete(f"/api/v1/tags/{tag['id']}", headers=headers).status_code == 204
    after_tag_delete = client.get(f"/api/v1/notes/{created['id']}", headers=headers)
    assert after_tag_delete.status_code == 200
    assert after_tag_delete.json()["category"] is None
    assert after_tag_delete.json()["tags"] == []
    assert after_tag_delete.json()["body"] == created["body"]


def test_categories_tags_and_assignments_are_isolated_between_users(client: TestClient) -> None:
    alice = register(client, "t08-alice@example.com")
    bob = register(client, "t08-bob@example.com")
    alice_headers = bearer(str(alice["access_token"]))
    bob_headers = bearer(str(bob["access_token"]))
    alice_category = client.post(
        "/api/v1/categories", headers=alice_headers, json={"name": "Alice 分类"}
    ).json()
    alice_tag = client.post(
        "/api/v1/tags", headers=alice_headers, json={"name": "Alice 标签"}
    ).json()
    assert client.get("/api/v1/categories", headers=bob_headers).json() == {"items": []}
    bob_same_name_tag = client.post(
        "/api/v1/tags", headers=bob_headers, json={"name": "Alice 标签"}
    )
    assert bob_same_name_tag.status_code == 201
    assert client.get("/api/v1/tags", headers=bob_headers).json() == {
        "items": [bob_same_name_tag.json()]
    }
    foreign_category_note = client.post(
        "/api/v1/notes",
        headers=bob_headers,
        json=note_payload(category_id=alice_category["id"]),
    )
    foreign_tag_note = client.post(
        "/api/v1/notes",
        headers=bob_headers,
        json=note_payload(tag_ids=[alice_tag["id"]]),
    )
    assert foreign_category_note.status_code == foreign_tag_note.status_code == 404
    assert foreign_category_note.json() == {
        "error": {"code": "CATEGORY_NOT_FOUND", "message": "the requested category was not found"}
    }
    assert client.get("/api/v1/notes", headers=bob_headers).json() == {"items": []}

    assert (
        client.delete(
            f"/api/v1/categories/{alice_category['id']}", headers=bob_headers
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/api/v1/tags/{alice_tag['id']}", headers=bob_headers).status_code
        == 404
    )
    assert UUID(alice_category["id"])


def test_categories_and_tags_require_authentication(client: TestClient) -> None:
    for method, path, payload in (
        ("get", "/api/v1/categories", None),
        ("post", "/api/v1/categories", {"name": "未授权分类"}),
        ("get", "/api/v1/tags", None),
        ("post", "/api/v1/tags", {"name": "未授权标签"}),
    ):
        response = (
            getattr(client, method)(path, json=payload)
            if payload
            else getattr(client, method)(path)
        )
        assert response.status_code == 401


def test_formal_note_without_category_or_tags_is_explicitly_uncategorized_and_untagged(
    client: TestClient,
) -> None:
    user = register(client, "t08-uncategorized@example.com")
    created = client.post(
        "/api/v1/notes",
        headers=bearer(str(user["access_token"])),
        json=note_payload(category_id=None, tag_ids=[]),
    )

    assert created.status_code == 201
    assert created.json()["category"] is None
    assert created.json()["tags"] == []
