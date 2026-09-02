"""Dependency-free static checks for the T01 runtime skeleton."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def require_files() -> None:
    required = (
        "docker-compose.yml",
        ".env.example",
        ".env.test.example",
        "backend/Dockerfile",
        "backend/pyproject.toml",
        "backend/app/main.py",
        "backend/app/migrations.py",
        "backend/migrations/001_runtime.sql",
        "backend/tests/test_api_contract.py",
        "frontend/Dockerfile",
        "frontend/package.json",
        "frontend/src/App.tsx",
        "worker/main.py",
        "docs/development/local-run.md",
    )
    missing = [path for path in required if not (ROOT / path).is_file()]
    if missing:
        raise AssertionError(f"missing required T01 files: {', '.join(missing)}")


def require_text(path: str, *needles: str) -> None:
    content = (ROOT / path).read_text(encoding="utf-8")
    missing = [needle for needle in needles if needle not in content]
    if missing:
        raise AssertionError(f"{path} is missing: {', '.join(missing)}")


def validate_package_manifest() -> None:
    package = json.loads((ROOT / "frontend/package.json").read_text(encoding="utf-8"))
    scripts = package["scripts"]
    for script in ("dev", "build", "typecheck"):
        if script not in scripts:
            raise AssertionError(f"frontend package is missing npm script: {script}")


def main() -> None:
    require_files()
    require_text(
        "docker-compose.yml",
        "pgvector/pgvector:pg16",
        '127.0.0.1:${API_PORT:-8000}:8000',
        '127.0.0.1:${WEB_PORT:-5173}:80',
        "condition: service_healthy",
        "FORMAL_DEMO: \"true\"",
        "AI_RUNTIME_MODE: real",
        "CONFIG_PROTECTION_KEY",
    )
    require_text(
        "backend/app/config.py",
        "must use PostgreSQL",
        "offline_test",
        "formal demonstrations must use real configured services",
    )
    require_text(
        "backend/app/main.py",
        '"/api/v1/test/ai/{capability}"',
        'settings.app_env == "test"',
        'settings.ai_runtime_mode == "offline_test"',
        "not settings.formal_demo",
    )
    require_text(
        "backend/Dockerfile",
        "${API_HOST:-127.0.0.1}",
        "${API_PORT:-8000}",
        '"exec uvicorn app.main:app',
    )
    require_text(".env.example", "AI_RUNTIME_MODE=real")
    require_text("backend/pyproject.toml", "cryptography", "keyring")
    if "CONFIG_PROTECTION_KEY_FILE" in (ROOT / ".env.example").read_text(encoding="utf-8"):
        raise AssertionError(".env.example must not expose a file-based protection-key fallback")
    require_text(
        "backend/app/migrations.py",
        "PostgreSQL 16 is required",
        "pgvector is required",
        "app_schema_migrations",
    )
    require_text("backend/migrations/001_runtime.sql", "CREATE EXTENSION IF NOT EXISTS vector")
    require_text(
        "docs/development/local-run.md",
        "不使用 Docker",
        "Python 3.12",
        "Node.js 22 LTS",
        ".\\.venv\\Scripts\\Activate.ps1",
        "$env:API_HOST",
        "$env:API_PORT",
    )
    validate_package_manifest()
    print("T01 static validation: PASS")


if __name__ == "__main__":
    main()
