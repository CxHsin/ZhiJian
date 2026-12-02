from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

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


def settings(tmp_path: Path) -> Settings:
    return Settings(
        app_env="test",
        ai_runtime_mode="offline_test",
        formal_demo=False,
        run_startup_checks=False,
        storage_root=tmp_path / "app-data",
    )


def configuration_payload(capability: str, *, failure: str | None = None) -> dict[str, object]:
    body: dict[str, object] = {
        "service_type": "json" if capability == "ocr" else "openai_compatible",
        "endpoint": f"https://{capability}.example.test/api",
        "api_key": f"{capability}-secret",
        "model": None if capability == "ocr" else f"{capability}-model",
        "dimension": 3 if capability == "embedding" else None,
    }
    if failure is not None:
        body.update({"status": "unavailable", "failure_category": failure})
    return body


def test_authenticated_capability_statuses_and_adapter_catalog_are_safe(tmp_path: Path) -> None:
    client = TestClient(create_app(settings(tmp_path)))
    with client:
        assert client.get("/api/v1/ai-capabilities").status_code == 401
        assert client.get("/api/v1/ai-service-adapters").status_code == 401

        user = register(client, "t05-status@example.com")
        headers = bearer(str(user["access_token"]))
        statuses = client.get("/api/v1/ai-capabilities", headers=headers)
        assert statuses.status_code == 200
        assert [item["status"] for item in statuses.json()["items"]] == [
            "not_configured",
            "not_configured",
            "not_configured",
        ]

        catalog = client.get("/api/v1/ai-service-adapters", headers=headers)
        assert catalog.status_code == 200
        assert {item["service_type"] for item in catalog.json()["items"]} == {
            "json",
            "cloudflare_ocr",
            "openai_compatible",
        }
        assert "api_key" not in catalog.text


def test_each_capability_can_be_tested_independently(tmp_path: Path) -> None:
    client = TestClient(create_app(settings(tmp_path)))
    with client:
        user = register(client, "t05-test@example.com")
        headers = bearer(str(user["access_token"]))
        for capability in ("ocr", "embedding", "llm"):
            response = client.post(
                f"/api/v1/ai-configurations/{capability}/test",
                headers=headers,
                json=configuration_payload(capability),
            )
            assert response.status_code == 200
            assert response.json()["status"] == "available"
            assert response.json()["test_kind"] == "deterministic"
            assert response.json().get("failure") is None


@pytest.mark.parametrize(
    ("capability", "category"),
    [
        ("ocr", "authentication"),
        ("embedding", "quota"),
        ("llm", "network_timeout"),
        ("ocr", "connection"),
        ("llm", "invalid_parameters"),
        ("embedding", "incompatible_response"),
        ("embedding", "dimension_mismatch"),
    ],
)
def test_connection_failures_are_safe_and_can_be_saved_unavailable(
    tmp_path: Path,
    capability: str,
    category: str,
) -> None:
    client = TestClient(
        create_app(
            settings(tmp_path),
            offline_responses={capability: {"failure": {"category": category}}},
        )
    )
    with client:
        user = register(client, f"t05-{capability}-{category}@example.com")
        headers = bearer(str(user["access_token"]))
        tested = client.post(
            f"/api/v1/ai-configurations/{capability}/test",
            headers=headers,
            json=configuration_payload(capability),
        )
        assert tested.status_code == 200
        assert tested.json()["status"] == "unavailable"
        assert tested.json()["failure"] == {
            "category": category,
            "recovery_direction": tested.json()["failure"]["recovery_direction"],
        }
        assert "provider raw details" not in tested.text

        saved = client.put(
            f"/api/v1/ai-configurations/{capability}",
            headers=headers,
            json=configuration_payload(capability, failure=category),
        )
        assert saved.status_code == 200
        assert saved.json()["status"] == "unavailable"
        assert saved.json()["failure_category"] == category
        assert saved.json()["recovery_direction"]

        statuses = client.get("/api/v1/ai-capabilities", headers=headers)
        item = next(item for item in statuses.json()["items"] if item["capability"] == capability)
        assert item["status"] == "unavailable"


def test_unconfigured_connection_test_is_distinct_and_does_not_use_another_user_key(
    tmp_path: Path,
) -> None:
    client = TestClient(create_app(settings(tmp_path)))
    with client:
        alice = register(client, "t05-alice@example.com")
        bob = register(client, "t05-bob@example.com")
        alice_headers = bearer(str(alice["access_token"]))
        bob_headers = bearer(str(bob["access_token"]))
        saved = client.put(
            "/api/v1/ai-configurations/ocr",
            headers=alice_headers,
            json=configuration_payload("ocr"),
        )
        assert saved.status_code == 200

        tested = client.post(
            "/api/v1/ai-configurations/ocr/test",
            headers=bob_headers,
            json={**configuration_payload("ocr"), "api_key": None},
        )
        assert tested.status_code == 200
        assert tested.json()["failure"]["category"] == "not_configured"
        assert "ocr-secret" not in tested.text


def test_existing_configuration_can_be_saved_unavailable_and_retested_with_masked_key(
    tmp_path: Path,
) -> None:
    client = TestClient(
        create_app(
            settings(tmp_path),
            offline_responses={"ocr": {"failure": {"category": "authentication"}}},
        )
    )
    with client:
        user = register(client, "t05-existing@example.com")
        headers = bearer(str(user["access_token"]))
        initial = configuration_payload("ocr")
        initial_response = client.put(
            "/api/v1/ai-configurations/ocr",
            headers=headers,
            json=initial,
        )
        assert initial_response.status_code == 200

        tested = client.post(
            "/api/v1/ai-configurations/ocr/test",
            headers=headers,
            json={**initial, "api_key": None},
        )
        assert tested.json()["failure"]["category"] == "authentication"

        saved = client.put(
            "/api/v1/ai-configurations/ocr",
            headers=headers,
            json={
                **initial,
                "api_key": None,
                "status": "unavailable",
                "failure_category": "authentication",
            },
        )
        assert saved.json()["status"] == "unavailable"
        assert saved.json()["recovery_direction"]

        retested = client.post(
            "/api/v1/ai-configurations/ocr/test",
            headers=headers,
            json={**initial, "api_key": None},
        )
        assert retested.json()["failure"]["category"] == "authentication"
