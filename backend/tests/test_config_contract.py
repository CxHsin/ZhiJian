from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ai import AIResult, ServiceConfig
from app.config import Settings
from app.main import create_app
from app.service_config import InMemoryAIConfigStore, ProtectionKeyProvider


def register(client: TestClient, email: str) -> dict[str, object]:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery staple"},
    )
    assert response.status_code == 201
    return response.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def config_payload(api_key: str, *, model: str = "vision-model") -> dict[str, object]:
    return {
        "service_type": "json",
        "endpoint": "https://ai.example.test/ocr",
        "api_key": api_key,
        "model": model,
    }


class MutableKeyProvider:
    def __init__(self, key: bytes) -> None:
        self.key = key

    def get_key(self) -> bytes:
        return self.key


@pytest.fixture
def config_client(
    tmp_path: Path,
) -> Iterator[tuple[TestClient, InMemoryAIConfigStore, MutableKeyProvider]]:
    settings = Settings(
        app_env="test",
        ai_runtime_mode="offline_test",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )
    key_provider = MutableKeyProvider(b"test-protection-key-v1")
    store = InMemoryAIConfigStore(settings, key_provider=key_provider)
    with TestClient(create_app(settings, ai_config_store=store)) as client:
        yield client, store, key_provider


def test_user_can_save_one_masked_config_per_capability_and_other_users_cannot_see_it(
    config_client: tuple[TestClient, InMemoryAIConfigStore, ProtectionKeyProvider],
) -> None:
    client, store, _ = config_client
    alice = register(client, "alice@example.com")
    bob = register(client, "bob@example.com")

    saved = client.put(
        "/api/v1/ai-configurations/ocr",
        headers=bearer(str(alice["access_token"])),
        json=config_payload("alice-super-secret"),
    )

    assert saved.status_code == 200
    body = saved.json()
    assert body["capability"] == "ocr"
    assert body["api_key_masked"] == "********"
    assert body["has_api_key"] is True
    assert "alice-super-secret" not in saved.text
    assert "api_key" not in body

    listed = client.get(
        "/api/v1/ai-configurations",
        headers=bearer(str(alice["access_token"])),
    )
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 1
    assert "alice-super-secret" not in listed.text

    bob_list = client.get(
        "/api/v1/ai-configurations",
        headers=bearer(str(bob["access_token"])),
    )
    assert bob_list.status_code == 200
    assert bob_list.json() == {"items": []}

    duplicate_capability = client.put(
        "/api/v1/ai-configurations/ocr",
        headers=bearer(str(alice["access_token"])),
        json=config_payload("alice-second-secret", model="another-model"),
    )
    assert duplicate_capability.status_code == 200
    assert duplicate_capability.json()["model"] == "another-model"
    assert len(store.list_for_user(alice["user"]["id"])) == 1


def test_replacement_never_returns_old_or_new_plaintext_and_delete_is_irreversible(
    config_client: tuple[TestClient, InMemoryAIConfigStore, ProtectionKeyProvider],
) -> None:
    client, _, _ = config_client
    alice = register(client, "alice@example.com")
    headers = bearer(str(alice["access_token"]))

    client.put(
        "/api/v1/ai-configurations/ocr",
        headers=headers,
        json=config_payload("old-secret"),
    )
    replaced = client.put(
        "/api/v1/ai-configurations/ocr",
        headers=headers,
        json=config_payload("new-secret"),
    )
    assert replaced.status_code == 200
    assert "old-secret" not in replaced.text
    assert "new-secret" not in replaced.text

    deleted = client.delete("/api/v1/ai-configurations/ocr", headers=headers)
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert client.get("/api/v1/ai-configurations/ocr", headers=headers).status_code == 404


def test_redacted_export_contains_no_plaintext_or_ciphertext(
    config_client: tuple[TestClient, InMemoryAIConfigStore, MutableKeyProvider],
) -> None:
    client, store, _ = config_client
    alice = register(client, "alice@example.com")
    headers = bearer(str(alice["access_token"]))
    client.put(
        "/api/v1/ai-configurations/ocr",
        headers=headers,
        json=config_payload("secret-not-for-export"),
    )

    export = store.export_redacted(alice["user"]["id"])
    serialized = str(export)

    assert "secret-not-for-export" not in serialized
    assert "encrypted_api_key" not in serialized
    assert "api_key" not in serialized


def test_lost_protection_key_marks_config_unavailable_and_allows_reentry(
    config_client: tuple[TestClient, InMemoryAIConfigStore, ProtectionKeyProvider],
) -> None:
    client, _, key_provider = config_client
    alice = register(client, "alice@example.com")
    headers = bearer(str(alice["access_token"]))
    client.put(
        "/api/v1/ai-configurations/ocr",
        headers=headers,
        json=config_payload("secret-before-key-loss"),
    )

    key_provider.key = b"a-different-protection-key"
    unavailable = client.get("/api/v1/ai-configurations/ocr", headers=headers)
    assert unavailable.status_code == 200
    assert unavailable.json()["status"] == "unavailable"
    assert unavailable.json()["requires_reentry"] is True
    assert unavailable.json()["has_api_key"] is False
    assert "secret-before-key-loss" not in unavailable.text

    repaired = client.put(
        "/api/v1/ai-configurations/ocr",
        headers=headers,
        json=config_payload("secret-after-reentry"),
    )
    assert repaired.status_code == 200
    assert repaired.json()["status"] == "available"
    assert "secret-after-reentry" not in repaired.text


def test_missing_protection_key_marks_config_unavailable(
    config_client: tuple[TestClient, InMemoryAIConfigStore, MutableKeyProvider],
) -> None:
    client, _, key_provider = config_client
    alice = register(client, "alice@example.com")
    headers = bearer(str(alice["access_token"]))
    client.put(
        "/api/v1/ai-configurations/ocr",
        headers=headers,
        json=config_payload("secret-before-key-loss"),
    )

    key_provider.key = b""
    unavailable = client.get("/api/v1/ai-configurations/ocr", headers=headers)

    assert unavailable.status_code == 200
    assert unavailable.json()["status"] == "unavailable"
    assert unavailable.json()["requires_reentry"] is True
    assert unavailable.json()["has_api_key"] is False
    assert "secret-before-key-loss" not in unavailable.text


def test_corrupt_ciphertext_marks_config_unavailable(
    config_client: tuple[TestClient, InMemoryAIConfigStore, MutableKeyProvider],
) -> None:
    client, store, _ = config_client
    alice = register(client, "alice@example.com")
    headers = bearer(str(alice["access_token"]))
    client.put(
        "/api/v1/ai-configurations/ocr",
        headers=headers,
        json=config_payload("secret-in-ciphertext"),
    )

    store.corrupt_secret_for_test(alice["user"]["id"], "ocr")
    unavailable = client.get("/api/v1/ai-configurations/ocr", headers=headers)

    assert unavailable.status_code == 200
    assert unavailable.json()["status"] == "unavailable"
    assert unavailable.json()["failure_category"] == "configuration_protection"
    assert unavailable.json()["requires_reentry"] is True
    assert "secret-in-ciphertext" not in unavailable.text


def test_authenticated_ai_contract_uses_user_configuration(
    tmp_path: Path,
) -> None:
    settings = Settings(
        app_env="test",
        ai_runtime_mode="real",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )
    key_provider = MutableKeyProvider(b"test-protection-key-v1")
    store = InMemoryAIConfigStore(settings, key_provider=key_provider)
    received: dict[str, object] = {}

    class CapturingAdapter:
        capability = "ocr"
        mode = "real"
        deterministic = False

        def invoke_with_timeout(
            self,
            request: dict[str, object],
            timeout_seconds: float,
        ) -> AIResult:
            received.update(request)
            assert timeout_seconds == 10.0
            return AIResult.success("ocr", {"text": "ocr"}, deterministic=False)

    fallback = ServiceConfig(
        capability="ocr",
        service_type="json",
        endpoint="not-a-valid-endpoint",
        api_key="fallback-secret",
    )
    with TestClient(
        create_app(
            settings,
            ai_config_store=store,
            real_services={"ocr": fallback},
            real_adapters={"ocr": CapturingAdapter()},
        )
    ) as client:
        alice = register(client, "alice@example.com")
        headers = bearer(str(alice["access_token"]))
        saved = client.put(
            "/api/v1/ai-configurations/ocr",
            headers=headers,
            json=config_payload("user-secret"),
        )
        assert saved.status_code == 200

        response = client.post(
            "/api/v1/test/ai/ocr",
            headers=headers,
            json={"image": "uploaded-image", "api_key": "request-secret"},
        )

    assert response.json()["payload"] == {"text": "ocr"}
    assert received == {"image": "uploaded-image"}


def test_authenticated_ai_contract_rejects_invalid_session(config_client) -> None:
    client, _, _ = config_client

    response = client.post(
        "/api/v1/test/ai/ocr",
        headers=bearer("invalid-session"),
        json={"image": "image"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_SESSION"


def test_authenticated_ai_contract_does_not_use_global_service_for_unconfigured_user(
    tmp_path: Path,
) -> None:
    settings = Settings(
        app_env="test",
        ai_runtime_mode="real",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )
    store = InMemoryAIConfigStore(settings, key_provider=MutableKeyProvider(b"test-key"))
    with TestClient(
        create_app(
            settings,
            ai_config_store=store,
            real_services={
                "ocr": ServiceConfig(
                    capability="ocr",
                    service_type="json",
                    endpoint="http://127.0.0.1:1",
                    api_key="shared-secret",
                )
            },
        )
    ) as client:
        alice = register(client, "alice@example.com")
        response = client.post(
            "/api/v1/test/ai/ocr",
            headers=bearer(str(alice["access_token"])),
            json={"image": "image"},
        )

    assert response.json()["failure"]["category"] == "not_configured"
    assert "shared-secret" not in response.text


def test_config_endpoint_requires_authentication_and_does_not_offer_admin_bypass(
    config_client: tuple[TestClient, InMemoryAIConfigStore, ProtectionKeyProvider],
) -> None:
    client, _, _ = config_client
    assert client.get("/api/v1/ai-configurations").status_code == 401
    assert client.get("/api/v1/ai-configurations/ocr").status_code == 401
