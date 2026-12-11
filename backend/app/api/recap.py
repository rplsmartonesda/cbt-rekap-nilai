"""Recap matrix query (Converted / Real) and single-cell manual score editor."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import ensure_session_exists, ensure_session_unlocked, get_db
from app.db.connection import transaction
from app.schemas.api import (
    GradeLevel,
    ManualScoreRequest,
    ManualScoreResponse,
    RecapMoveRowsRequest,
    RecapStyleRequest,
    RecapViewMode,
)
from app.services.attendance import list_tu_subjects
from app.services.conversion import (
    ScoreInput,
    convert_subject_scores,
    list_conversion_rules,
    resolve_effective_rule,
)
from app.services.normalization import decimal_to_clean_str, parse_decimal_value
from app.services.preferences_service import validate_hex_color
from app.services.recap_styles import STYLE_FIELDS, load_grade_styles

router = APIRouter(prefix="/api/sessions/{session_id}", tags=["recap"])


@router.get("/recap/{grade_level}")
def get_grade_recap(
    session_id: int,
    grade_level: GradeLevel,
    view_mode: RecapViewMode = Query(default="CONVERTED"),
    class_name: str | None = Query(default=None),
    q: str | None = Query(default=None),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    ensure_session_exists(conn, session_id)

    # Distinct class list for filter dropdown
    classes = [
        str(r[0])
        for r in conn.execute(
            """
            SELECT DISTINCT class_name
            FROM students
            WHERE session_id = ? AND grade_level = ?
            ORDER BY class_name
            """,
            (session_id, grade_level),
        ).fetchall()
    ]

    total_students = int(
        conn.execute(
            "SELECT COUNT(*) FROM students WHERE session_id = ? AND grade_level = ?",
            (session_id, grade_level),
        ).fetchone()[0]
    )

    # Filtered students query
    where_clauses = ["session_id = ?", "grade_level = ?"]
    params: list[Any] = [session_id, grade_level]
    if class_name:
        where_clauses.append("class_name = ?")
        params.append(class_name)
    if q and q.strip():
        needle = f"%{q.strip().upper()}%"
        where_clauses.append("(full_name_norm LIKE ? OR UPPER(participant_code) LIKE ?)")
        params.extend([needle, needle])

    students = conn.execute(
        f"""
        SELECT id, participant_code, full_name, class_label_raw, class_name, exam_shift, sort_order
        FROM students
        WHERE {' AND '.join(where_clauses)}
        ORDER BY sort_order, id
        """,
        params,
    ).fetchall()

    subjects = conn.execute(
        """
        SELECT id, canonical_key, display_name, sort_order
        FROM subjects
        WHERE session_id = ? AND grade_level = ?
        ORDER BY sort_order, id
        """,
        (session_id, grade_level),
    ).fetchall()

    rules_cache = list_conversion_rules(conn, session_id)
    subj_ids = [int(s["id"]) for s in subjects]

    # Load ALL scores for this grade's subjects (full subject pool needed so linear min/max stays accurate
    # even when the user filters the UI table to a single class_name or search query!)
    scores_by_subject: dict[int, list[ScoreInput]] = {sid: [] for sid in subj_ids}
    if subj_ids:
        placeholders = ",".join("?" for _ in subj_ids)
        score_rows = conn.execute(
            f"""
            SELECT student_id, subject_id, status, score_real, source_type
            FROM scores
            WHERE session_id = ? AND subject_id IN ({placeholders})
            """,
            [session_id, *subj_ids],
        ).fetchall()
        for sr in score_rows:
            sid = int(sr["subject_id"])
            scores_by_subject[sid].append(
                ScoreInput(
                    student_id=int(sr["student_id"]),
                    status=sr["status"],
                    score_real=Decimal(sr["score_real"]) if sr["score_real"] is not None else None,
                    source_type=sr["source_type"],
                )
            )

    subjects_out: list[dict[str, Any]] = []
    # Map (student_id, subject_id) -> cell dict
    cell_lookup: dict[tuple[int, int], dict[str, Any]] = {}

    for sb in subjects:
        subj_id = int(sb["id"])
        rule = resolve_effective_rule(conn, session_id, grade_level, subj_id, rules_cache=rules_cache)
        conv_res = convert_subject_scores(scores_by_subject[subj_id], rule)

        subjects_out.append(
            {
                "id": subj_id,
                "canonical_key": str(sb["canonical_key"]),
                "display_name": str(sb["display_name"]),
                "sort_order": int(sb["sort_order"]),
                "effective_rule": {
                    "scope": rule.scope,
                    "mode": rule.mode,
                    "min_target": decimal_to_clean_str(rule.min_target) if rule.min_target is not None else None,
                    "max_target": decimal_to_clean_str(rule.max_target) if rule.max_target is not None else None,
                    "decimal_places": rule.decimal_places,
                    "zero_as_tu": rule.zero_as_tu,
                },
                "stats": {
                    "total_entries": conv_res.total_entries,
                    "tu_count": conv_res.tu_count,
                    "bypass_count": conv_res.bypass_count,
                    "actual_min_real": decimal_to_clean_str(conv_res.actual_min_real)
                    if conv_res.actual_min_real is not None
                    else None,
                    "actual_max_real": decimal_to_clean_str(conv_res.actual_max_real)
                    if conv_res.actual_max_real is not None
                    else None,
                },
            }
        )

        for st_id, conv in conv_res.scores_by_student.items():
            real_str = (
                decimal_to_clean_str(conv.raw_score)
                if conv.raw_score is not None
                else None
            )
            if view_mode == "REAL":
                display_val = "TU" if (conv.raw_score is None) else real_str
                is_tu_display = conv.raw_score is None
            else:
                display_val = conv.display_value
                is_tu_display = conv.is_tu

            cell_lookup[(st_id, subj_id)] = {
                "display_value": display_val,
                "real_value": real_str,
                "status": "TU" if is_tu_display else "SCORED",
                "source_type": conv.source_type,
                "is_tu": is_tu_display,
                "is_bypassed": conv.is_bypassed,
                "is_zero_as_tu": conv.is_zero_as_tu if view_mode == "CONVERTED" else False,
            }

    tu_subjects = list_tu_subjects(conn, session_id, grade_level)
    rows_out: list[dict[str, Any]] = []
    for idx, st in enumerate(students, start=1):
        st_id = int(st["id"])
        student_tu = tu_subjects.get(st_id, [])
        cells: dict[str, dict[str, Any]] = {}
        for subj_id in subj_ids:
            cell = cell_lookup.get((st_id, subj_id))
            if cell is not None:
                cells[str(subj_id)] = cell
        rows_out.append(
            {
                "no": idx,
                "student_id": st_id,
                "participant_code": str(st["participant_code"]),
                "full_name": str(st["full_name"]),
                "class_label_raw": str(st["class_label_raw"]),
                "class_name": str(st["class_name"]),
                "tu_count": len(student_tu),
                "tu_subjects": student_tu,
                "cells": cells,
            }
        )

    return {
        "session_id": session_id,
        "grade_level": grade_level,
        "view_mode": view_mode,
        "classes": classes,
        "total_students": total_students,
        "filtered_students": len(rows_out),
        "subjects": subjects_out,
        "rows": rows_out,
        "formatting": load_grade_styles(conn, session_id, grade_level),
    }


@router.put("/recap/styles")
def update_recap_styles(
    session_id: int,
    body: RecapStyleRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, int | bool]:
    ensure_session_unlocked(conn, session_id)
    provided = set(body.model_fields_set) & set(STYLE_FIELDS)
    if not body.clear and not provided:
        raise HTTPException(status_code=400, detail="Pilih warna, tebal huruf, atau hapus format.")
    updates: dict[str, str | bool | None] = {}
    for key in provided:
        value = getattr(body, key)
        if key.endswith("_color") and value is not None:
            try:
                value = validate_hex_color(value)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        updates[key] = value

    if body.scope == "ROW":
        targets = [(sid, None) for sid in dict.fromkeys(body.student_ids)]
        table, key_columns = "recap_row_styles", ("student_id",)
    elif body.scope == "COLUMN":
        targets = [(None, sid) for sid in dict.fromkeys(body.subject_ids)]
        table, key_columns = "recap_column_styles", ("subject_id",)
    else:
        targets = list(dict.fromkeys((cell.student_id, cell.subject_id) for cell in body.cells))
        table, key_columns = "recap_cell_styles", ("student_id", "subject_id")
    if not targets:
        raise HTTPException(status_code=400, detail="Pilih minimal satu sel, baris, atau kolom.")

    student_ids = {sid for sid, _ in targets if sid is not None}
    subject_ids = {sid for _, sid in targets if sid is not None}
    if student_ids:
        placeholders = ",".join("?" for _ in student_ids)
        valid = {
            int(row[0]) for row in conn.execute(
                f"SELECT id FROM students WHERE session_id = ? AND grade_level = ? AND id IN ({placeholders})",
                (session_id, body.grade_level, *student_ids),
            ).fetchall()
        }
        if valid != student_ids:
            raise HTTPException(status_code=400, detail="Ada siswa yang tidak sesuai dengan tingkat aktif.")
    if subject_ids:
        placeholders = ",".join("?" for _ in subject_ids)
        valid = {
            int(row[0]) for row in conn.execute(
                f"SELECT id FROM subjects WHERE session_id = ? AND grade_level = ? AND id IN ({placeholders})",
                (session_id, body.grade_level, *subject_ids),
            ).fetchall()
        }
        if valid != subject_ids:
            raise HTTPException(status_code=400, detail="Ada mapel yang tidak sesuai dengan tingkat aktif.")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    key_sql = " AND ".join(f"{column} = ?" for column in key_columns)
    with transaction(conn):
        for student_id, subject_id in targets:
            keys = tuple(value for value in (student_id, subject_id) if value is not None)
            if body.clear:
                conn.execute(
                    f"DELETE FROM {table} WHERE session_id = ? AND {key_sql}",
                    (session_id, *keys),
                )
                continue
            existing = conn.execute(
                f"SELECT {', '.join(STYLE_FIELDS)} FROM {table} WHERE session_id = ? AND {key_sql}",
                (session_id, *keys),
            ).fetchone()
            merged = {field: existing[field] if existing is not None else None for field in STYLE_FIELDS}
            merged.update(updates)
            if all(value is None for value in merged.values()):
                conn.execute(f"DELETE FROM {table} WHERE session_id = ? AND {key_sql}", (session_id, *keys))
                continue
            columns = ("session_id", *key_columns, *STYLE_FIELDS)
            values = (session_id, *keys, *(int(merged[field]) if field == "bold" and merged[field] is not None else merged[field] for field in STYLE_FIELDS))
            conn.execute(
                f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)}) "
                f"ON CONFLICT ({', '.join(('session_id', *key_columns))}) DO UPDATE SET "
                + ", ".join(f"{field} = excluded.{field}" for field in STYLE_FIELDS),
                values,
            )
        conn.execute("UPDATE exam_sessions SET updated_at = ? WHERE id = ?", (now, session_id))
    return {"saved": True, "count": len(targets)}


@router.post("/recap/rows/move")
def move_recap_rows(
    session_id: int,
    body: RecapMoveRowsRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, int | bool]:
    ensure_session_unlocked(conn, session_id)
    ordered = [
        int(row[0]) for row in conn.execute(
            "SELECT id FROM students WHERE session_id = ? AND grade_level = ? ORDER BY sort_order, id",
            (session_id, body.grade_level),
        ).fetchall()
    ]
    selected = set(body.student_ids)
    if not selected.issubset(set(ordered)):
        raise HTTPException(status_code=400, detail="Ada siswa yang tidak sesuai dengan tingkat aktif.")
    before = ordered.copy()
    indices = range(1, len(ordered)) if body.direction == "UP" else range(len(ordered) - 2, -1, -1)
    for index in indices:
        if body.direction == "UP" and ordered[index] in selected and ordered[index - 1] not in selected:
            ordered[index - 1], ordered[index] = ordered[index], ordered[index - 1]
        elif body.direction == "DOWN" and ordered[index] in selected and ordered[index + 1] not in selected:
            ordered[index], ordered[index + 1] = ordered[index + 1], ordered[index]
    if ordered == before:
        return {"moved": False, "count": 0}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with transaction(conn):
        conn.executemany(
            "UPDATE students SET sort_order = ? WHERE id = ? AND session_id = ?",
            [(index, student_id, session_id) for index, student_id in enumerate(ordered, start=1)],
        )
        conn.execute("UPDATE exam_sessions SET updated_at = ? WHERE id = ?", (now, session_id))
    return {"moved": True, "count": len(selected)}


@router.patch("/scores/manual", response_model=ManualScoreResponse)
def manual_edit_score(
    session_id: int,
    body: ManualScoreRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> ManualScoreResponse:
    ensure_session_unlocked(conn, session_id)

    stu = conn.execute(
        "SELECT id, grade_level FROM students WHERE id = ? AND session_id = ?",
        (body.student_id, session_id),
    ).fetchone()
    if stu is None:
        raise HTTPException(status_code=404, detail=f"Siswa ID {body.student_id} tidak ditemukan di sesi ini.")

    subj = conn.execute(
        "SELECT id, grade_level FROM subjects WHERE id = ? AND session_id = ?",
        (body.subject_id, session_id),
    ).fetchone()
    if subj is None:
        raise HTTPException(status_code=404, detail=f"Mapel ID {body.subject_id} tidak ditemukan di sesi ini.")

    if stu["grade_level"] != subj["grade_level"]:
        raise HTTPException(
            status_code=400,
            detail="Tingkat kelas siswa tidak cocok dengan tingkat kelas mata pelajaran.",
        )

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if body.action == "CLEAR":
        with transaction(conn):
            conn.execute(
                "DELETE FROM scores WHERE session_id = ? AND student_id = ? AND subject_id = ?",
                (session_id, body.student_id, body.subject_id),
            )
            conn.execute("UPDATE exam_sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        return ManualScoreResponse(
            student_id=body.student_id,
            subject_id=body.subject_id,
            action="CLEAR",
            status=None,
            score_real=None,
            source_type=None,
        )

    if body.action == "SET_TU":
        with transaction(conn):
            conn.execute(
                """
                INSERT INTO scores (
                    session_id, student_id, subject_id, status, score_real,
                    source_type, last_batch_id, updated_at
                ) VALUES (?, ?, ?, 'TU', NULL, 'MANUAL', NULL, ?)
                ON CONFLICT (student_id, subject_id) DO UPDATE SET
                    status      = 'TU',
                    score_real  = NULL,
                    source_type = 'MANUAL',
                    updated_at  = excluded.updated_at
                """,
                (session_id, body.student_id, body.subject_id, now),
            )
            conn.execute("UPDATE exam_sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        return ManualScoreResponse(
            student_id=body.student_id,
            subject_id=body.subject_id,
            action="SET_TU",
            status="TU",
            score_real=None,
            source_type="MANUAL",
        )

    # SET_SCORE
    dec = parse_decimal_value(body.score_real)
    if dec is None:
        raise HTTPException(status_code=400, detail="score_real wajib diisi untuk aksi SET_SCORE.")
    if dec < Decimal("0") or dec > Decimal("1000"):
        raise HTTPException(status_code=400, detail="Nilai real harus berada pada rentang 0 sampai 1000.")
    score_str = decimal_to_clean_str(dec)

    with transaction(conn):
        conn.execute(
            """
            INSERT INTO scores (
                session_id, student_id, subject_id, status, score_real,
                source_type, last_batch_id, updated_at
            ) VALUES (?, ?, ?, 'SCORED', ?, 'MANUAL', NULL, ?)
            ON CONFLICT (student_id, subject_id) DO UPDATE SET
                status      = 'SCORED',
                score_real  = excluded.score_real,
                source_type = 'MANUAL',
                updated_at  = excluded.updated_at
            """,
            (session_id, body.student_id, body.subject_id, score_str, now),
        )
        conn.execute("UPDATE exam_sessions SET updated_at = ? WHERE id = ?", (now, session_id))

    return ManualScoreResponse(
        student_id=body.student_id,
        subject_id=body.subject_id,
        action="SET_SCORE",
        status="SCORED",
        score_real=score_str,
        source_type="MANUAL",
    )
