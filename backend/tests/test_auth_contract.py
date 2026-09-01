from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def register(client: TestClient, email: str, password: str) -> dict[str, object]:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert response.status_code == 201
    return response.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_returns_session_without_password_or_cacheable_secret(client: TestClient) -> None:
    password = "correct horse battery staple"

    response = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": password},
    )

    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["user"]["email"] == "alice@example.com"
    assert body["user"]["role"] == "user"
    assert body["user"]["status"] == "active"
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str)
    assert password not in response.text
    assert "password" not in body["user"]


def test_duplicate_registration_and_login_failure_are_safe(client: TestClient) -> None:
    register(client, "alice@example.com", "correct horse battery staple")

    duplicate = client.post(
        "/api/v1/auth/register",
        json={"email": " ALICE@EXAMPLE.COM ", "password": "another password"},
    )
    wrong_password = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "wrong password"},
    )
    unknown_user = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "wrong password"},
    )

    assert duplicate.status_code == 409
    assert duplicate.json() == {
        "error": {
            "code": "ACCOUNT_ALREADY_EXISTS",
            "message": "an account with this email already exists",
        }
    }
    assert wrong_password.status_code == 401
    assert unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json() == {
        "error": {"code": "INVALID_CREDENTIALS", "message": "email or password is incorrect"}
    }
    assert "wrong password" not in wrong_password.text


def test_login_success_returns_a_new_authenticated_session(client: TestClient) -> None:
    register(client, "alice@example.com", "correct horse battery staple")

    response = client.post(
        "/api/v1/auth/login",
        json={"email": " ALICE@EXAMPLE.COM ", "password": "correct horse battery staple"},
    )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["user"]["email"] == "alice@example.com"
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str)
    assert body["access_token"]


def test_login_me_and_logout_control_authenticated_session(client: TestClient) -> None:
    body = register(client, "alice@example.com", "correct horse battery staple")
    token = str(body["access_token"])

    me = client.get("/api/v1/auth/me", headers=bearer(token))
    logout = client.post("/api/v1/auth/logout", headers=bearer(token))
    after_logout = client.get("/api/v1/auth/me", headers=bearer(token))

    assert me.status_code == 200
    assert me.json() == body["user"]
    assert logout.status_code == 204
    assert logout.content == b""
    assert after_logout.status_code == 401
    assert after_logout.json() == {
        "error": {
            "code": "INVALID_SESSION",
            "message": "the authentication session is invalid or expired",
        }
    }


def test_disabled_account_blocks_new_and_existing_product_requests(client: TestClient) -> None:
    body = register(client, "disabled@example.com", "correct horse battery staple")
    token = str(body["access_token"])
    user_id = str(body["user"]["id"])

    disable = client.post(f"/api/v1/test/auth/users/{user_id}/disable")
    existing_session = client.get("/api/v1/auth/me", headers=bearer(token))
    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": "disabled@example.com", "password": "correct horse battery staple"},
    )

    assert disable.status_code == 204
    assert existing_session.status_code == 403
    assert existing_session.json() == {
        "error": {"code": "ACCOUNT_DISABLED", "message": "this account is disabled"}
    }
    assert new_login.status_code == 403
    assert new_login.json() == {
        "error": {"code": "ACCOUNT_DISABLED", "message": "this account is disabled"}
    }

    enable = client.post(f"/api/v1/test/auth/users/{user_id}/enable")
    restored_session = client.get("/api/v1/auth/me", headers=bearer(token))
    assert enable.status_code == 204
    assert restored_session.status_code == 200
    assert restored_session.json()["id"] == user_id


def test_owned_resource_contract_enforces_owner_boundary(client: TestClient) -> None:
    alice = register(client, "alice@example.com", "alice password")
    bob = register(client, "bob@example.com", "bob password")
    alice_headers = bearer(str(alice["access_token"]))
    bob_headers = bearer(str(bob["access_token"]))

    created = client.post(
        "/api/v1/test/owned-resources",
        headers=alice_headers,
        json={"value": "alice-private-value"},
    )
    resource_id = created.json()["id"]

    alice_list = client.get("/api/v1/test/owned-resources", headers=alice_headers)
    bob_list = client.get("/api/v1/test/owned-resources", headers=bob_headers)
    bob_detail = client.get(f"/api/v1/test/owned-resources/{resource_id}", headers=bob_headers)
    bob_update = client.put(
        f"/api/v1/test/owned-resources/{resource_id}",
        headers=bob_headers,
        json={"value": "bob-must-not-overwrite"},
    )
    bob_delete = client.delete(f"/api/v1/test/owned-resources/{resource_id}", headers=bob_headers)
    alice_detail = client.get(f"/api/v1/test/owned-resources/{resource_id}", headers=alice_headers)

    assert created.status_code == 201
    assert created.json() == {"id": resource_id, "value": "alice-private-value"}
    assert alice_list.status_code == 200
    assert alice_list.json() == {"items": [{"id": resource_id, "value": "alice-private-value"}]}
    assert bob_list.status_code == 200
    assert bob_list.json() == {"items": []}
    assert bob_detail.status_code == bob_update.status_code == bob_delete.status_code == 404
    assert "alice-private-value" not in bob_detail.text
    assert alice_detail.status_code == 200
    assert alice_detail.json()["value"] == "alice-private-value"


def test_test_only_auth_and_resource_endpoints_are_absent_from_demo(tmp_path) -> None:
    settings = Settings(
        app_env="demo",
        ai_runtime_mode="real",
        formal_demo=True,
        storage_root=tmp_path / "app-data",
    )

    client = TestClient(create_app(settings))
    auth_fixture = client.post("/api/v1/test/auth/users/not-a-user/disable")
    resource_fixture = client.get("/api/v1/test/owned-resources")
    client.close()

    assert auth_fixture.status_code == 404
    assert resource_fixture.status_code == 404
