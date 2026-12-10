"""Map religion exam variants into one AGAMA column per grade."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from app.db.connection import transaction
from app.services.normalization import normalize_subject_key
from app.services.snapshot_service import create_snapshot


def is_religion_subject(name: str) -> bool:
    key = normalize_subject_key(name)
    return key in {"AGAMA", "PAI", "PABP", "PENDIDIKAN AGAMA ISLAM"} or (
        "AGAMA" in key and ("ISLAM" in key or "KRISTEN" in key)
    )


def _score_priority(row: sqlite3.Row) -> tuple[int, int, datetime]:
    raw_time = str(row["updated_at"] or "")
    try:
        timestamp = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        timestamp = timestamp.astimezone(timezone.utc)
    except ValueError:
        timestamp = datetime.min.replace(tzinfo=timezone.utc)
    return (
        1 if row["status"] == "SCORED" else 0,
        {"MANUAL": 3, "CBT_XLS": 2, "MASTER_IMPORT": 1}.get(str(row["source_type"]), 0),
        timestamp,
    )


def consolidate_religion_subjects(conn: sqlite3.Connection, session_id: int) -> dict[str, int]:
    """Merge legacy Islam/Kristen subjects and scores, preserving a pre-merge snapshot."""
    subjects = conn.execute(
        "SELECT id, grade_level, canonical_key, display_name, sort_order FROM subjects "
        "WHERE session_id = ? ORDER BY sort_order, id",
        (session_id,),
    ).fetchall()
    groups: dict[str, list[sqlite3.Row]] = {}
    for subject in subjects:
        if is_religion_subject(str(subject["canonical_key"])) or is_religion_subject(str(subject["display_name"])):
            groups.setdefault(str(subject["grade_level"]), []).append(subject)

    changes = {
        grade: group for grade, group in groups.items()
        if len(group) > 1 or normalize_subject_key(str(group[0]["canonical_key"])) != "AGAMA"
    }
    if not changes:
        return {"grades": 0, "subjects_removed": 0, "score_conflicts": 0, "snapshot_id": 0}

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    removed = 0
    score_conflicts = 0
    with transaction(conn):
        snapshot_id = create_snapshot(
            conn, session_id, "Sebelum penggabungan kolom Agama (Islam/Kristen)", commit=False
        )
        for grade, group in changes.items():
            target = min(
                group,
                key=lambda subject: (
                    0 if normalize_subject_key(str(subject["canonical_key"])) == "AGAMA" else
                    1 if "ISLAM" in normalize_subject_key(str(subject["display_name"])) else 2,
                    int(subject["sort_order"]),
                    int(subject["id"]),
                ),
            )
            target_id = int(target["id"])
            for source in group:
                source_id = int(source["id"])
                if source_id == target_id:
                    continue

                for source_score in conn.execute(
                    "SELECT * FROM scores WHERE session_id = ? AND subject_id = ?",
                    (session_id, source_id),
                ).fetchall():
                    target_score = conn.execute(
                        "SELECT * FROM scores WHERE student_id = ? AND subject_id = ?",
                        (int(source_score["student_id"]), target_id),
                    ).fetchone()
                    if target_score is None:
                        conn.execute(
                            "UPDATE scores SET subject_id = ?, updated_at = ? WHERE id = ?",
                            (target_id, now, int(source_score["id"])),
                        )
                        continue

                    if (source_score["status"] == "SCORED" and target_score["status"] == "SCORED"
                            and source_score["score_real"] != target_score["score_real"]):
                        score_conflicts += 1
                    if _score_priority(source_score) > _score_priority(target_score):
                        conn.execute(
                            """UPDATE scores SET status = ?, score_real = ?, source_type = ?,
                               last_batch_id = ?, updated_at = ? WHERE id = ?""",
                            (
                                source_score["status"], source_score["score_real"],
                                source_score["source_type"], source_score["last_batch_id"],
                                now, int(target_score["id"]),
                            ),
                        )
                    conn.execute("DELETE FROM scores WHERE id = ?", (int(source_score["id"]),))

                conn.execute("UPDATE subject_aliases SET subject_id = ? WHERE subject_id = ?", (target_id, source_id))
                conn.execute("UPDATE import_batch_files SET mapped_subject_id = ? WHERE mapped_subject_id = ?", (target_id, source_id))
                target_rule = conn.execute(
                    "SELECT id FROM conversion_rules WHERE session_id = ? AND scope = 'SUBJECT' AND subject_id = ?",
                    (session_id, target_id),
                ).fetchone()
                if target_rule is None:
                    conn.execute(
                        "UPDATE conversion_rules SET subject_id = ?, updated_at = ? WHERE session_id = ? AND scope = 'SUBJECT' AND subject_id = ?",
                        (target_id, now, session_id, source_id),
                    )
                else:
                    conn.execute(
                        "DELETE FROM conversion_rules WHERE session_id = ? AND scope = 'SUBJECT' AND subject_id = ?",
                        (session_id, source_id),
                    )
                conn.execute("DELETE FROM subjects WHERE id = ?", (source_id,))
                removed += 1

            if normalize_subject_key(str(target["canonical_key"])) != "AGAMA":
                conn.execute(
                    "UPDATE subjects SET canonical_key = 'AGAMA', display_name = 'AGAMA' WHERE id = ?",
                    (target_id,),
                )
            conn.execute(
                "UPDATE scores SET updated_at = ? WHERE session_id = ? AND subject_id = ?",
                (now, session_id, target_id),
            )

        if score_conflicts:
            conn.execute(
                "UPDATE snapshots SET label = ? WHERE id = ?",
                (f"Sebelum penggabungan kolom Agama ({score_conflicts} konflik nilai tersimpan)", snapshot_id),
            )
        conn.execute("UPDATE exam_sessions SET updated_at = ? WHERE id = ?", (now, session_id))

    return {
        "grades": len(changes),
        "subjects_removed": removed,
        "score_conflicts": score_conflicts,
        "snapshot_id": snapshot_id,
    }
