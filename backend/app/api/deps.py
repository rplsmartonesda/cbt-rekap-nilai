"""Shared FastAPI dependencies and helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterator

from fastapi import HTTPException, Request

from app.db.connection import get_connection


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    """Yield a managed SQLite connection bound to the app's configured db_path."""
    db_path: Path | str | None = getattr(request.app.state, "db_path", None)
    conn = get_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


def get_staging_root(request: Request) -> Path | None:
    """Return app-configured staging directory (or None to use default config)."""
    return getattr(request.app.state, "staging_dir", None)


def ensure_session_exists(conn: sqlite3.Connection, session_id: int) -> sqlite3.Row:
    """Fetch an exam session or raise HTTP 404 in Indonesian."""
    row = conn.execute(
        "SELECT * FROM exam_sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=f"Sesi ujian dengan ID {session_id} tidak ditemukan.",
        )
    return row


def ensure_session_unlocked(conn: sqlite3.Connection, session_id: int) -> sqlite3.Row:
    """Ensure session exists and is not finalized/locked (raises HTTP 423 if locked)."""
    row = ensure_session_exists(conn, session_id)
    if bool(row["is_locked"]):
        raise HTTPException(
            status_code=423,
            detail="Sesi ini sudah berstatus Selesai (Terkunci). Buka kunci sesi terlebih dahulu untuk mengubah data.",
        )
    return row
