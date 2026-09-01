from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_sqlite_fallback_is_rejected() -> None:
    with pytest.raises(ValidationError, match="must use PostgreSQL"):
        Settings(database_url="sqlite:///./not-supported.db")


def test_offline_mode_cannot_be_marked_as_formal_demo() -> None:
    with pytest.raises(ValidationError, match="cannot be combined"):
        Settings(app_env="demo", ai_runtime_mode="offline_test", formal_demo=True)
