"""Runtime configuration with explicit local/demo/test boundaries."""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RuntimeEnvironment = Literal["development", "test", "demo"]
AIRuntimeMode = Literal["real", "offline_test"]


class Settings(BaseSettings):
    """Configuration read from environment variables or a local ``.env`` file.

    The API deliberately accepts PostgreSQL URLs only. A SQLite fallback would make
    local tests look green while violating the deployment contract.
    """

    model_config = SettingsConfigDict(
        env_file=(".env",),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "ZhiJian"
    app_version: str = "0.1.0"
    app_env: RuntimeEnvironment = "development"
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    frontend_origin: str = "http://127.0.0.1:5173"
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"

    database_url: str = "postgresql://wayfinder:wayfinder@127.0.0.1:5432/wayfinder"
    db_connect_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    migrations_dir: Path = Path(__file__).resolve().parent.parent / "migrations"
    storage_root: Path = Path("./data/app")
    max_image_bytes: int = Field(default=10 * 1024 * 1024, ge=1, le=50 * 1024 * 1024)
    run_startup_checks: bool = True

    ai_runtime_mode: AIRuntimeMode = "real"
    formal_demo: bool = False
    worker_poll_interval_seconds: float = Field(default=5.0, gt=0, le=3600)
    config_protection_key_env_var: str = "CONFIG_PROTECTION_KEY"
    config_protection_key_service: str = "zhijian"
    config_protection_key_account: str = "configuration"

    @field_validator("database_url")
    @classmethod
    def validate_database_scheme(cls, value: str) -> str:
        scheme = urlparse(value).scheme.lower()
        if scheme not in {"postgres", "postgresql"}:
            raise ValueError(
                "DATABASE_URL must use PostgreSQL; SQLite or file stores are not supported"
            )
        return value

    @model_validator(mode="after")
    def validate_runtime_boundary(self) -> Settings:
        if self.ai_runtime_mode == "offline_test" and self.formal_demo:
            raise ValueError(
                "AI_RUNTIME_MODE=offline_test cannot be combined with FORMAL_DEMO=true; "
                "formal demonstrations must use real configured services"
            )
        if self.ai_runtime_mode == "offline_test" and self.app_env not in {"test", "development"}:
            raise ValueError(
                "AI_RUNTIME_MODE=offline_test is only allowed in test or development environments"
            )
        if not self.run_startup_checks and self.app_env == "demo":
            raise ValueError("RUN_STARTUP_CHECKS=false is only allowed outside formal demo mode")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def offline_ai_isolation_label(self) -> str:
        if self.ai_runtime_mode == "offline_test":
            return "test-only-deterministic"
        return "real-service-adapters"

    def public_summary(self) -> dict[str, object]:
        """Return safe runtime metadata; never include secret-bearing settings."""

        return {
            "environment": self.app_env,
            "formal_demo": self.formal_demo,
            "ai_runtime": self.ai_runtime_mode,
            "offline_ai_isolation": self.offline_ai_isolation_label,
            "storage_root_configured": bool(str(self.storage_root)),
            "database_backend": "postgresql",
        }


def get_settings() -> Settings:
    """Build settings at process startup so invalid configuration fails early."""

    return Settings()
