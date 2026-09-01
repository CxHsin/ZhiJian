"""Mountable application storage preparation."""

from __future__ import annotations

from pathlib import Path

from .config import Settings

REQUIRED_STORAGE_DIRECTORIES = ("images", "tmp")


def prepare_storage(settings: Settings) -> dict[str, object]:
    """Create the directories required by the application on first startup."""

    root = Path(settings.storage_root)
    root.mkdir(parents=True, exist_ok=True)
    created = []
    for directory in REQUIRED_STORAGE_DIRECTORIES:
        path = root / directory
        path.mkdir(parents=True, exist_ok=True)
        created.append(directory)
    return {"status": "ok", "root": str(root), "directories": created}


def check_storage(settings: Settings) -> dict[str, object]:
    root = Path(settings.storage_root)
    missing = [name for name in REQUIRED_STORAGE_DIRECTORIES if not (root / name).is_dir()]
    if not root.is_dir() or missing:
        return {
            "status": "error",
            "message": "application storage directories are not available",
        }
    return {
        "status": "ok",
        "root": str(root),
        "directories": list(REQUIRED_STORAGE_DIRECTORIES),
    }
