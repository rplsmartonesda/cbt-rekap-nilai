"""Audit history (`import_batches`) and Undo snapshot endpoints."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import ensure_session_exists, ensure_session_unlocked, get_db
from app.schemas.api import BatchFileOut, ImportBatchOut, RestoreSnapshotRequest, SnapshotOut
from app.services.snapshot_service import list_snapshots, restore_snapshot

router = APIRouter(prefix="/api/sessions/{session_id}", tags=["snapshots"])


@router.get("/batches", response_model=list[ImportBatchOut])
def get_import_batches(
    session_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> list[ImportBatchOut]:
    ensure_session_exists(conn, session_id)
    batch_rows = conn.execute(
        """
        SELECT * FROM import_batches
        WHERE session_id = ?
        ORDER BY id DESC
        """,
        (session_id,),
    ).fetchall()

    batch_ids = [int(b["id"]) for b in batch_rows]
    files_by_batch: dict[int, list[BatchFileOut]] = {bid: [] for bid in batch_ids}

    if batch_ids:
        placeholders = ",".join("?" for _ in batch_ids)
        file_rows = conn.execute(
            f"""
            SELECT * FROM import_batch_files
            WHERE batch_id IN ({placeholders})
            ORDER BY id
            """,
            batch_ids,
        ).fetchall()
        for fr in file_rows:
            bid = int(fr["batch_id"])
            try:
                summary = json.loads(fr["summary_json"])
            except Exception:
                summary = {}
            files_by_batch[bid].append(
                BatchFileOut(
                    id=int(fr["id"]),
                    filename=str(fr["filename"]),
                    detected_grade=fr["detected_grade"],
                    detected_subject=fr["detected_subject"],
                    mapped_subject_id=int(fr["mapped_subject_id"])
                    if fr["mapped_subject_id"] is not None
                    else None,
                    cbt_exported_at=fr["cbt_exported_at"],
                    summary=summary,
                )
            )

    return [
        ImportBatchOut(
            id=int(b["id"]),
            session_id=int(b["session_id"]),
            batch_type=str(b["batch_type"]),
            snapshot_id=int(b["snapshot_id"]) if b["snapshot_id"] is not None else None,
            file_count=int(b["file_count"]),
            matched_count=int(b["matched_count"]),
            updated_followup=int(b["updated_followup"]),
            preserved_count=int(b["preserved_count"]),
            new_tu_count=int(b["new_tu_count"]),
            unmatched_count=int(b["unmatched_count"]),
            created_at=str(b["created_at"]),
            files=files_by_batch[int(b["id"])],
        )
        for b in batch_rows
    ]


@router.get("/snapshots", response_model=list[SnapshotOut])
def get_snapshots(
    session_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> list[SnapshotOut]:
    ensure_session_exists(conn, session_id)
    snaps = list_snapshots(conn, session_id)
    return [
        SnapshotOut(
            id=s.id,
            session_id=s.session_id,
            label=s.label,
            created_at=s.created_at,
            payload_bytes=s.payload_bytes,
        )
        for s in snaps
    ]


@router.post("/snapshots/{snapshot_id}/restore")
def restore_session_snapshot(
    session_id: int,
    snapshot_id: int,
    body: RestoreSnapshotRequest | None = None,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    ensure_session_unlocked(conn, session_id)
    opts = body or RestoreSnapshotRequest()
    return restore_snapshot(
        conn,
        session_id,
        snapshot_id,
        create_safety_snapshot=opts.create_safety_snapshot,
        restore_conversion_rules=opts.restore_conversion_rules,
    )
