"""Application configuration and runtime path resolution."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "cbt-rekap-nilai"
DB_FILENAME = "cbt_rekap_nilai.db"


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def get_backend_root() -> Path:
    """Return the backend root directory (or PyInstaller bundle root)."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[1]


def get_data_dir() -> Path:
    """Resolve and ensure the writable data directory for SQLite storage.

    Priority:
    1. Explicit `CBT_REKAP_DATA_DIR` environment variable (useful for tests/custom installs).
    2. `%LOCALAPPDATA%\\cbt-rekap-nilai` in production / frozen builds.
    3. `<backend_root>/data` during local development.
    """
    override = os.environ.get("CBT_REKAP_DATA_DIR", "").strip()
    if override:
        data_dir = Path(override)
    elif is_frozen() or os.environ.get("CBT_REKAP_ENV", "").lower() == "production":
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        data_dir = base / APP_NAME
    else:
        data_dir = get_backend_root() / "data"

    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def get_db_path() -> Path:
    """Return the active SQLite database file path."""
    return get_data_dir() / DB_FILENAME


def get_static_dir() -> Path:
    """Return the directory containing the compiled offline frontend assets."""
    return get_backend_root() / "static"
