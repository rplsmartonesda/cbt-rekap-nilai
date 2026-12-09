"""Shared pytest fixtures for CBT Rekap Nilai backend tests."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterator
import sqlite3

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.connection import get_connection  # noqa: E402
from app.db.migrations import run_migrations  # noqa: E402


@pytest.fixture(scope="session")
def sample_data_dir() -> Path:
    path = REPO_ROOT / "sample_data"
    assert path.is_dir(), f"sample_data/ tidak ditemukan di {path}"
    return path


@pytest.fixture()
def db_conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db_file = tmp_path / "test_rekap.db"
    conn = get_connection(db_file)
    run_migrations(conn)
    try:
        yield conn
    finally:
        conn.close()
