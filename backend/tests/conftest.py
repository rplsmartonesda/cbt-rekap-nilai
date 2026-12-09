"""Shared pytest fixtures for CBT Rekap Nilai backend tests."""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path
from typing import Iterator

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
SAMPLE_DATA_DIR = REPO_ROOT / "sample_data"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.connection import get_connection  # noqa: E402
from app.db.migrations import run_migrations  # noqa: E402


def sample_data_available() -> bool:
    """Return True when real sample_data/ files exist and CI skip override is not set."""
    if os.environ.get("CBT_REKAP_SKIP_SAMPLE_DATA", "").strip() in ("1", "true", "TRUE", "yes"):
        return False
    return SAMPLE_DATA_DIR.is_dir() and any(SAMPLE_DATA_DIR.glob("*.xls"))


@pytest.fixture(scope="session")
def sample_data_dir() -> Path:
    if not sample_data_available():
        pytest.skip("sample_data tidak tersedia di lingkungan CI")
    return SAMPLE_DATA_DIR


@pytest.fixture()
def db_conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db_file = tmp_path / "test_rekap.db"
    conn = get_connection(db_file)
    run_migrations(conn)
    try:
        yield conn
    finally:
        conn.close()
