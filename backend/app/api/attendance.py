"""Upload, preview, and apply selected attendance entries for one CBT session."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import PureWindowsPath
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import ensure_session_exists, ensure_session_unlocked, get_db
from app.db.connection import transaction
from app.services.attendance import load_attendance_preview
from app.services.attendance_importer import MAX_UPLOAD_BYTES, parse_attendance_xlsx
from app.services.snapshot_service import create_snapshot

router = APIRouter(prefix="/api/sessions/{session_id}/attendance", tags=["attendance"])


class ApplyAttendanceRequest(BaseModel):
    revision: str
    selection_keys: list[str] = Field(min_length=1, max_length=20_000)


@router.get("")
def get_attendance(
    session_id: int, conn: sqlite3.Connection = Depends(get_db)
) -> dict[str, Any] | None:
    ensure_session_exists(conn, session_id)
    return load_attendance_preview(conn, session_id)


@router.post("")
def upload_attendance(
    session_id: int,
    file: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    ensure_session_unlocked(conn, session_id)
    filename = PureWindowsPath(file.filename or "").name
    if not filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Pilih file ketidakhadiran berformat .xlsx.")
    sheets = parse_attendance_xlsx(file.file.read(MAX_UPLOAD_BYTES + 1))
    records_json = json.dumps(sheets, ensure_ascii=False, separators=(",", ":"))

    with transaction(conn):
        conn.execute("BEGIN IMMEDIATE")
        ensure_session_unlocked(conn, session_id)
        conn.execute(
            """
            INSERT INTO attendance_workbooks (session_id, revision, filename, records_json, uploaded_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                revision = excluded.revision, filename = excluded.filename,
                records_json = excluded.records_json, uploaded_at = excluded.uploaded_at
            """,
            (session_id, uuid4().hex, filename, records_json, datetime.now(timezone.utc).isoformat()),
        )
        return load_attendance_preview(conn, session_id)


@router.post("/apply")
def apply_attendance(
    session_id: int,
    body: ApplyAttendanceRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, int]:
    selected = set(body.selection_keys)
    with transaction(conn):
        conn.execute("BEGIN IMMEDIATE")
        ensure_session_unlocked(conn, session_id)
        preview = load_attendance_preview(conn, session_id)
        if preview is None or preview["revision"] != body.revision:
            raise HTTPException(status_code=409, detail="File ketidakhadiran sudah berubah. Muat ulang preview.")
        available = {row["selection_key"] for row in preview["rows"] if row["selection_key"] is not None}
        if not selected.issubset(available):
            raise HTTPException(status_code=409, detail="Beberapa pilihan sudah berubah. Periksa ulang preview.")

        snapshot_id = create_snapshot(conn, session_id, "Sebelum menerapkan TU dari ketidakhadiran", commit=False)
        now = datetime.now(timezone.utc).isoformat()
        conn.executemany(
            """
            INSERT INTO scores (session_id, student_id, subject_id, status, score_real, source_type, updated_at)
            VALUES (?, ?, ?, 'TU', NULL, 'MANUAL', ?)
            """,
            ((session_id, *map(int, key.split(":")), now) for key in sorted(selected)),
        )
        conn.execute("UPDATE exam_sessions SET updated_at = ? WHERE id = ?", (now, session_id))
    return {"applied": len(selected), "snapshot_id": snapshot_id}
