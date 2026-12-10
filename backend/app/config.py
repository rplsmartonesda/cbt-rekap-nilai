"""Application configuration, metadata, and runtime path resolution."""

from __future__ import annotations

import os
import sys
from pathlib import Path

try:
    from app import _build_meta as _build_meta
except ImportError:
    _build_meta = None

APP_NAME = "CBT Rekap Nilai"
APP_SLUG = "cbt-rekap-nilai"
APP_VERSION = str(getattr(_build_meta, "APP_VERSION", "0.1.0")).strip().lstrip("vV.") or "0.1.0"
DB_FILENAME = "cbt_rekap_nilai.db"

# Public release source for in-app updates. Network checks are optional and
# offline use remains available; environment/build metadata may override it.
DEFAULT_GITHUB_REPO = str(getattr(_build_meta, "DEFAULT_GITHUB_REPO", "rplsmartonesda/cbt-rekap-nilai")) or "rplsmartonesda/cbt-rekap-nilai"
UPDATE_MANIFEST_URL = os.environ.get("CBT_REKAP_UPDATE_MANIFEST_URL", "").strip()


def get_github_repo() -> str:
    """Return configured GitHub owner/repo slug (env override or built-in default)."""
    return os.environ.get("CBT_REKAP_GITHUB_REPO", DEFAULT_GITHUB_REPO).strip().strip("/")


def get_update_manifest_url() -> str:
    """Return configured update manifest URL (supports direct URL or GitHub repo fallback)."""
    explicit = os.environ.get("CBT_REKAP_UPDATE_MANIFEST_URL", UPDATE_MANIFEST_URL).strip()
    if explicit:
        return explicit
    repo = get_github_repo()
    if repo and "/" in repo:
        return f"https://github.com/{repo}/releases/latest/download/latest.json"
    return ""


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
    2. OS-native user data directory in production / frozen builds:
       - Windows (`win32`): `%LOCALAPPDATA%\\cbt-rekap-nilai`
       - macOS (`darwin`): `~/Library/Application Support/cbt-rekap-nilai`
       - Linux/POSIX: `$XDG_DATA_HOME/cbt-rekap-nilai` or `~/.local/share/cbt-rekap-nilai`
    3. `<backend_root>/data` during local development.
    """
    override = os.environ.get("CBT_REKAP_DATA_DIR", "").strip()
    if override:
        data_dir = Path(override)
    elif is_frozen() or os.environ.get("CBT_REKAP_ENV", "").lower() == "production":
        if sys.platform == "win32":
            local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
            base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            xdg_data = os.environ.get("XDG_DATA_HOME", "").strip()
            base = Path(xdg_data) if xdg_data else Path.home() / ".local" / "share"
        data_dir = base / APP_SLUG
    else:
        data_dir = get_backend_root() / "data"

    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def get_db_path() -> Path:
    """Return the active SQLite database file path."""
    return get_data_dir() / DB_FILENAME


def get_staging_dir() -> Path:
    """Return the directory for temporary preview-before-commit uploaded files."""
    staging = get_data_dir() / "staging"
    staging.mkdir(parents=True, exist_ok=True)
    return staging


def get_static_dir() -> Path:
    """Return the directory containing the compiled offline frontend assets.

    When frozen via PyInstaller (--onedir / macOS .app bundle):
    1. Check `Path(sys._MEIPASS) / 'static'` first.
    2. Check `Path(sys.executable).resolve().parent / 'static'`.
    3. Check macOS `.app` bundle fallback `Path(sys.executable).resolve().parent.parent / 'Resources' / 'static'`.
    In dev mode:
    - `<backend>/static`.
    """
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            meipass_static = Path(meipass) / "static"
            if meipass_static.exists():
                return meipass_static
        exe_parent = Path(sys.executable).resolve().parent
        sibling_static = exe_parent / "static"
        if sibling_static.exists():
            return sibling_static
        resources_static = exe_parent.parent / "Resources" / "static"
        if resources_static.exists():
            return resources_static
        return sibling_static
    return Path(__file__).resolve().parent.parent / "static"
