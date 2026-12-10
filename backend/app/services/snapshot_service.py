"""Atomic session snapshot & Undo/Restore service with FK cascade protection."""

from __future__ import annotations

import gzip
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.db.connection import transaction

SNAPSHOT_PAYLOAD_VERSION = 2


@dataclass(slots=True)
class SnapshotMetadata:
    id: int
    session_id: int
    label: str
    created_at: str
    payload_bytes: int


def _rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def session_has_data(conn: sqlite3.Connection, session_id: int) -> bool:
    """Return True if the session already contains any students, subjects, or scores."""
    for table in ("students", "subjects", "scores"):
        row = conn.execute(
            f"SELECT 1 FROM {table} WHERE session_id = ? LIMIT 1",
            (session_id,),
        ).fetchone()
        if row is not None:
            return True
    return False


def create_snapshot(
    conn: sqlite3.Connection,
    session_id: int,
    label: str,
    *,
    commit: bool = True,
) -> int:
    """Capture a gzip-compressed JSON snapshot of a session's working state.

    Captures `students`, `subjects`, `subject_aliases`, `scores`, conversion rules, and recap formatting.
    Pass `commit=False` when calling inside an outer `transaction(conn)` block.
    """
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    payload = {
        "version": SNAPSHOT_PAYLOAD_VERSION,
        "session_id": session_id,
        "captured_at": now,
        "students": _rows_to_dicts(
            conn.execute(
                "SELECT * FROM students WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        ),
        "subjects": _rows_to_dicts(
            conn.execute(
                "SELECT * FROM subjects WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        ),
        "subject_aliases": _rows_to_dicts(
            conn.execute(
                "SELECT * FROM subject_aliases WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        ),
        "scores": _rows_to_dicts(
            conn.execute(
                "SELECT * FROM scores WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        ),
        "conversion_rules": _rows_to_dicts(
            conn.execute(
                "SELECT * FROM conversion_rules WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        ),
        "recap_row_styles": _rows_to_dicts(conn.execute(
            "SELECT * FROM recap_row_styles WHERE session_id = ? ORDER BY student_id", (session_id,)
        ).fetchall()),
        "recap_column_styles": _rows_to_dicts(conn.execute(
            "SELECT * FROM recap_column_styles WHERE session_id = ? ORDER BY subject_id", (session_id,)
        ).fetchall()),
        "recap_cell_styles": _rows_to_dicts(conn.execute(
            "SELECT * FROM recap_cell_styles WHERE session_id = ? ORDER BY student_id, subject_id", (session_id,)
        ).fetchall()),
    }

    compressed = gzip.compress(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        compresslevel=6,
    )

    def _insert() -> int:
        cur = conn.execute(
            """
            INSERT INTO snapshots (session_id, label, payload_gzip, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, label, compressed, now),
        )
        return int(cur.lastrowid)

    if commit:
        with transaction(conn):
            return _insert()
    return _insert()


def list_snapshots(conn: sqlite3.Connection, session_id: int) -> list[SnapshotMetadata]:
    """Return snapshots for a session ordered newest-first."""
    rows = conn.execute(
        """
        SELECT id, session_id, label, created_at, LENGTH(payload_gzip) AS payload_bytes
        FROM snapshots
        WHERE session_id = ?
        ORDER BY id DESC
        """,
        (session_id,),
    ).fetchall()
    return [
        SnapshotMetadata(
            id=int(r["id"]),
            session_id=int(r["session_id"]),
            label=str(r["label"]),
            created_at=str(r["created_at"]),
            payload_bytes=int(r["payload_bytes"]),
        )
        for r in rows
    ]


def restore_snapshot(
    conn: sqlite3.Connection,
    session_id: int,
    snapshot_id: int,
    *,
    create_safety_snapshot: bool = True,
    restore_conversion_rules: bool = False,
) -> dict[str, int | None]:
    """Atomically restore a session's `students`, `subjects`, `subject_aliases`, and `scores`.

    FK Cascade & Audit Protection behavior:
    - `import_batches` and `import_batch_files` are NEVER deleted so the audit trail stays intact.
      Any `import_batch_files.mapped_subject_id` pointing to a subject that still exists in the
      restored snapshot is preserved instead of being lost to `ON DELETE SET NULL`.
    - By default (`restore_conversion_rules=False`), current `conversion_rules` for `GLOBAL`,
      `GRADE`, and any `SUBJECT` whose `subject_id` exists in the restored snapshot are preserved
      (protected from `ON DELETE CASCADE` on `subjects`). Set `restore_conversion_rules=True`
      to also roll back conversion rules to the snapshot's exact state.
    - When `create_safety_snapshot=True` (default), a safety snapshot of the pre-restore state
      is saved first so Undo itself can be undone/redone.
    """
    snap_row = conn.execute(
        "SELECT id, session_id, label, payload_gzip FROM snapshots WHERE id = ? AND session_id = ?",
        (snapshot_id, session_id),
    ).fetchone()
    if snap_row is None:
        raise ValueError(f"Snapshot #{snapshot_id} tidak ditemukan untuk sesi #{session_id}.")

    payload = json.loads(gzip.decompress(snap_row["payload_gzip"]).decode("utf-8"))
    if int(payload.get("session_id", -1)) != session_id:
        raise ValueError("Payload snapshot tidak cocok dengan session_id target.")

    restored_subjects: list[dict[str, Any]] = payload.get("subjects", [])
    restored_students: list[dict[str, Any]] = payload.get("students", [])
    restored_aliases: list[dict[str, Any]] = payload.get("subject_aliases", [])
    restored_scores: list[dict[str, Any]] = payload.get("scores", [])
    snapshot_rules: list[dict[str, Any]] = payload.get("conversion_rules", [])
    restored_style_rows = {table: payload.get(table, []) for table in (
        "recap_row_styles", "recap_column_styles", "recap_cell_styles"
    )}

    restored_subject_ids = {int(s["id"]) for s in restored_subjects}

    safety_snapshot_id: int | None = None

    with transaction(conn):
        if create_safety_snapshot:
            safety_snapshot_id = create_snapshot(
                conn,
                session_id,
                f"Safety snapshot sebelum restore #{snapshot_id} ({snap_row['label']})",
                commit=False,
            )

        # 1. Preserve valid conversion_rules before deleting subjects (FK Cascade Protection)
        if restore_conversion_rules:
            rules_to_write = [
                r
                for r in snapshot_rules
                if r["scope"] != "SUBJECT" or (r["subject_id"] is not None and int(r["subject_id"]) in restored_subject_ids)
            ]
        else:
            current_rules = _rows_to_dicts(
                conn.execute(
                    "SELECT * FROM conversion_rules WHERE session_id = ? ORDER BY id",
                    (session_id,),
                ).fetchall()
            )
            rules_to_write = [
                r
                for r in current_rules
                if r["scope"] != "SUBJECT" or (r["subject_id"] is not None and int(r["subject_id"]) in restored_subject_ids)
            ]

        # 2. Preserve audit log subject links for subjects that remain valid after restore
        batch_file_subject_links = [
            (int(r["id"]), int(r["mapped_subject_id"]))
            for r in conn.execute(
                """
                SELECT ibf.id, ibf.mapped_subject_id
                FROM import_batch_files ibf
                JOIN import_batches ib ON ib.id = ibf.batch_id
                WHERE ib.session_id = ? AND ibf.mapped_subject_id IS NOT NULL
                """,
                (session_id,),
            ).fetchall()
            if int(r["mapped_subject_id"]) in restored_subject_ids
        ]

        existing_batch_ids = {
            int(r[0])
            for r in conn.execute(
                "SELECT id FROM import_batches WHERE session_id = ?",
                (session_id,),
            ).fetchall()
        }

        # 3. Clear session state in child -> parent order (import_batches untouched)
        conn.execute("DELETE FROM scores WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM subject_aliases WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM conversion_rules WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM students WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM subjects WHERE session_id = ?", (session_id,))

        # 4. Re-insert subjects with original IDs
        for s in restored_subjects:
            conn.execute(
                """
                INSERT INTO subjects (
                    id, session_id, grade_level, canonical_key, display_name, sort_order, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    s["id"],
                    session_id,
                    s["grade_level"],
                    s["canonical_key"],
                    s["display_name"],
                    s["sort_order"],
                    s["created_at"],
                ),
            )

        # 5. Re-insert students with original IDs
        for st in restored_students:
            conn.execute(
                """
                INSERT INTO students (
                    id, session_id, grade_level, participant_code, full_name, full_name_norm,
                    class_label_raw, class_name, exam_shift, sort_order, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    st["id"],
                    session_id,
                    st["grade_level"],
                    st["participant_code"],
                    st["full_name"],
                    st["full_name_norm"],
                    st["class_label_raw"],
                    st["class_name"],
                    st["exam_shift"],
                    st["sort_order"],
                    st["created_at"],
                ),
            )

        # 6. Re-insert subject aliases
        for al in restored_aliases:
            conn.execute(
                """
                INSERT INTO subject_aliases (
                    id, session_id, grade_level, raw_name_norm, subject_id
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    al["id"],
                    session_id,
                    al["grade_level"],
                    al["raw_name_norm"],
                    al["subject_id"],
                ),
            )

        # 7. Re-insert scores with original IDs
        for sc in restored_scores:
            batch_id = sc.get("last_batch_id")
            if batch_id is not None and int(batch_id) not in existing_batch_ids:
                batch_id = None
            conn.execute(
                """
                INSERT INTO scores (
                    id, session_id, student_id, subject_id, status, score_real,
                    source_type, last_batch_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sc["id"],
                    session_id,
                    sc["student_id"],
                    sc["subject_id"],
                    sc["status"],
                    sc["score_real"],
                    sc["source_type"],
                    batch_id,
                    sc["updated_at"],
                ),
            )

        # Recreate saved presentation after students and subjects regain their original IDs.
        for table, rows in restored_style_rows.items():
            columns = ("session_id", "student_id", "subject_id", "background_color", "text_color", "bold")
            if table == "recap_row_styles":
                columns = tuple(column for column in columns if column != "subject_id")
            elif table == "recap_column_styles":
                columns = tuple(column for column in columns if column != "student_id")
            for style in rows:
                conn.execute(
                    f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
                    tuple(style[column] for column in columns),
                )

        # 8. Re-insert protected conversion_rules
        for rule in rules_to_write:
            conn.execute(
                """
                INSERT INTO conversion_rules (
                    id, session_id, scope, grade_level, subject_id, mode,
                    min_target, max_target, min_real_override, max_real_override,
                    decimal_places, zero_as_tu, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rule["id"],
                    session_id,
                    rule["scope"],
                    rule["grade_level"],
                    rule["subject_id"],
                    rule["mode"],
                    rule["min_target"],
                    rule["max_target"],
                    rule["min_real_override"],
                    rule["max_real_override"],
                    rule["decimal_places"],
                    rule["zero_as_tu"],
                    rule["updated_at"],
                ),
            )

        # 9. Re-attach audit log subject references for subjects still present
        for bf_id, subj_id in batch_file_subject_links:
            conn.execute(
                "UPDATE import_batch_files SET mapped_subject_id = ? WHERE id = ?",
                (subj_id, bf_id),
            )

    return {
        "restored_snapshot_id": snapshot_id,
        "safety_snapshot_id": safety_snapshot_id,
        "students_restored": len(restored_students),
        "subjects_restored": len(restored_subjects),
        "aliases_restored": len(restored_aliases),
        "scores_restored": len(restored_scores),
        "conversion_rules_kept": len(rules_to_write),
    }
