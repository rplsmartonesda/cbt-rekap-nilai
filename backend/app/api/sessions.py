"""Exam session CRUD, overview statistics, subject ordering, and aliases."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import ensure_session_exists, ensure_session_unlocked, get_db
from app.db.connection import transaction
from app.schemas.api import (
    GradeLevel,
    GradeOverviewOut,
    SessionCreateRequest,
    SessionOut,
    SessionOverviewOut,
    SessionUpdateRequest,
    SubjectAliasOut,
    SubjectCreateRequest,
    SubjectOut,
    SubjectRenameRequest,
    SubjectReorderRequest,
)
from app.services.normalization import VALID_GRADES, normalize_subject_key, normalize_whitespace

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def _row_to_session_out(conn: sqlite3.Connection, row: sqlite3.Row) -> SessionOut:
    sid = int(row["id"])
    stu_cnt = conn.execute(
        "SELECT COUNT(*) FROM students WHERE session_id = ?", (sid,)
    ).fetchone()[0]
    subj_cnt = conn.execute(
        "SELECT COUNT(*) FROM subjects WHERE session_id = ?", (sid,)
    ).fetchone()[0]
    return SessionOut(
        id=sid,
        name=str(row["name"]),
        academic_year=row["academic_year"],
        semester=row["semester"],
        is_active=bool(row["is_active"]),
        is_locked=bool(row["is_locked"]),
        locked_at=row["locked_at"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        student_count=int(stu_cnt),
        subject_count=int(subj_cnt),
    )


@router.get("", response_model=list[SessionOut])
def list_sessions(conn: sqlite3.Connection = Depends(get_db)) -> list[SessionOut]:
    rows = conn.execute(
        "SELECT * FROM exam_sessions ORDER BY is_active DESC, updated_at DESC, id DESC"
    ).fetchall()
    return [_row_to_session_out(conn, r) for r in rows]


@router.post("", response_model=SessionOut, status_code=201)
def create_session(
    body: SessionCreateRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> SessionOut:
    name = normalize_whitespace(body.name)
    if not name:
        raise HTTPException(status_code=400, detail="Nama sesi ujian tidak boleh kosong.")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with transaction(conn):
        existing_count = conn.execute("SELECT COUNT(*) FROM exam_sessions").fetchone()[0]
        activate = body.set_active or existing_count == 0
        if activate:
            conn.execute("UPDATE exam_sessions SET is_active = 0")
        cur = conn.execute(
            """
            INSERT INTO exam_sessions (name, academic_year, semester, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                normalize_whitespace(body.academic_year) if body.academic_year else None,
                normalize_whitespace(body.semester) if body.semester else None,
                1 if activate else 0,
                now,
                now,
            ),
        )
        sid = int(cur.lastrowid)

    row = conn.execute("SELECT * FROM exam_sessions WHERE id = ?", (sid,)).fetchone()
    return _row_to_session_out(conn, row)


@router.patch("/{session_id}", response_model=SessionOut)
def update_session(
    session_id: int,
    body: SessionUpdateRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> SessionOut:
    row = ensure_session_unlocked(conn, session_id)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    new_name = normalize_whitespace(body.name) if body.name is not None else str(row["name"])
    if not new_name:
        raise HTTPException(status_code=400, detail="Nama sesi ujian tidak boleh kosong.")
    new_year = (
        (normalize_whitespace(body.academic_year) or None)
        if body.academic_year is not None
        else row["academic_year"]
    )
    new_sem = (
        (normalize_whitespace(body.semester) or None)
        if body.semester is not None
        else row["semester"]
    )

    with transaction(conn):
        conn.execute(
            """
            UPDATE exam_sessions
            SET name = ?, academic_year = ?, semester = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_name, new_year, new_sem, now, session_id),
        )

    updated = conn.execute("SELECT * FROM exam_sessions WHERE id = ?", (session_id,)).fetchone()
    return _row_to_session_out(conn, updated)


@router.delete("/{session_id}")
def delete_session(
    session_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, object]:
    row = ensure_session_unlocked(conn, session_id)
    was_active = bool(row["is_active"])
    with transaction(conn):
        conn.execute("DELETE FROM exam_sessions WHERE id = ?", (session_id,))
        if was_active:
            latest = conn.execute(
                "SELECT id FROM exam_sessions ORDER BY updated_at DESC, id DESC LIMIT 1"
            ).fetchone()
            if latest is not None:
                conn.execute("UPDATE exam_sessions SET is_active = 1 WHERE id = ?", (latest["id"],))
    return {"deleted": True, "session_id": session_id}


@router.post("/{session_id}/activate", response_model=SessionOut)
def activate_session(
    session_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> SessionOut:
    ensure_session_exists(conn, session_id)
    with transaction(conn):
        conn.execute("UPDATE exam_sessions SET is_active = 0")
        conn.execute("UPDATE exam_sessions SET is_active = 1 WHERE id = ?", (session_id,))
    row = conn.execute("SELECT * FROM exam_sessions WHERE id = ?", (session_id,)).fetchone()
    return _row_to_session_out(conn, row)


@router.post("/{session_id}/deactivate", response_model=SessionOut)
def deactivate_session(
    session_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> SessionOut:
    """Deactivate (unselect) an active session without deleting any of its data."""
    ensure_session_exists(conn, session_id)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with transaction(conn):
        conn.execute(
            "UPDATE exam_sessions SET is_active = 0, updated_at = ? WHERE id = ?",
            (now, session_id),
        )
    row = conn.execute("SELECT * FROM exam_sessions WHERE id = ?", (session_id,)).fetchone()
    return _row_to_session_out(conn, row)


@router.post("/{session_id}/lock", response_model=SessionOut)
def lock_session(
    session_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> SessionOut:
    """Finalize and lock a session into Read-Only Archive mode."""
    ensure_session_exists(conn, session_id)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with transaction(conn):
        conn.execute(
            "UPDATE exam_sessions SET is_locked = 1, locked_at = ?, updated_at = ? WHERE id = ?",
            (now, now, session_id),
        )
    row = conn.execute("SELECT * FROM exam_sessions WHERE id = ?", (session_id,)).fetchone()
    return _row_to_session_out(conn, row)


@router.post("/{session_id}/unlock", response_model=SessionOut)
def unlock_session(
    session_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> SessionOut:
    """Unlock a finalized session to allow emergency edits or re-uploads."""
    ensure_session_exists(conn, session_id)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with transaction(conn):
        conn.execute(
            "UPDATE exam_sessions SET is_locked = 0, locked_at = NULL, updated_at = ? WHERE id = ?",
            (now, session_id),
        )
    row = conn.execute("SELECT * FROM exam_sessions WHERE id = ?", (session_id,)).fetchone()
    return _row_to_session_out(conn, row)


@router.get("/{session_id}/overview", response_model=SessionOverviewOut)
def session_overview(
    session_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> SessionOverviewOut:
    sess_row = ensure_session_exists(conn, session_id)
    grades_out: list[GradeOverviewOut] = []

    for g in VALID_GRADES:
        stu_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM students WHERE session_id = ? AND grade_level = ?",
                (session_id, g),
            ).fetchone()[0]
        )
        subj_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM subjects WHERE session_id = ? AND grade_level = ?",
                (session_id, g),
            ).fetchone()[0]
        )
        score_stats = conn.execute(
            """
            SELECT
                SUM(CASE WHEN sc.status = 'SCORED' THEN 1 ELSE 0 END) AS scored_cnt,
                SUM(CASE WHEN sc.status = 'TU' THEN 1 ELSE 0 END) AS tu_cnt,
                COUNT(*) AS total_cnt
            FROM scores sc
            JOIN subjects sb ON sb.id = sc.subject_id
            WHERE sc.session_id = ? AND sb.grade_level = ?
            """,
            (session_id, g),
        ).fetchone()
        scored_cnt = int(score_stats["scored_cnt"] or 0)
        tu_cnt = int(score_stats["tu_cnt"] or 0)
        total_entries = int(score_stats["total_cnt"] or 0)
        completion_pct = round((scored_cnt / total_entries) * 100, 1) if total_entries > 0 else 0.0
        grades_out.append(
            GradeOverviewOut(
                grade_level=g,  # type: ignore[arg-type]
                student_count=stu_cnt,
                subject_count=subj_cnt,
                scored_count=scored_cnt,
                tu_count=tu_cnt,
                total_entries=total_entries,
                completion_pct=completion_pct,
            )
        )

    rules_cnt = int(
        conn.execute("SELECT COUNT(*) FROM conversion_rules WHERE session_id = ?", (session_id,)).fetchone()[0]
    )
    batches_cnt = int(
        conn.execute("SELECT COUNT(*) FROM import_batches WHERE session_id = ?", (session_id,)).fetchone()[0]
    )
    snaps_cnt = int(
        conn.execute("SELECT COUNT(*) FROM snapshots WHERE session_id = ?", (session_id,)).fetchone()[0]
    )

    return SessionOverviewOut(
        session=_row_to_session_out(conn, sess_row),
        grades=grades_out,
        conversion_rules_count=rules_cnt,
        batches_count=batches_cnt,
        snapshots_count=snaps_cnt,
    )


@router.get("/{session_id}/subjects", response_model=list[SubjectOut])
def list_subjects(
    session_id: int,
    grade_level: GradeLevel | None = Query(default=None),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[SubjectOut]:
    ensure_session_exists(conn, session_id)
    if grade_level is not None:
        rows = conn.execute(
            """
            SELECT sb.*,
                   COALESCE(SUM(CASE WHEN sc.status = 'SCORED' THEN 1 ELSE 0 END), 0) AS scored_count,
                   COALESCE(SUM(CASE WHEN sc.status = 'TU' THEN 1 ELSE 0 END), 0) AS tu_count
            FROM subjects sb
            LEFT JOIN scores sc ON sc.subject_id = sb.id
            WHERE sb.session_id = ? AND sb.grade_level = ?
            GROUP BY sb.id
            ORDER BY sb.sort_order, sb.id
            """,
            (session_id, grade_level),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT sb.*,
                   COALESCE(SUM(CASE WHEN sc.status = 'SCORED' THEN 1 ELSE 0 END), 0) AS scored_count,
                   COALESCE(SUM(CASE WHEN sc.status = 'TU' THEN 1 ELSE 0 END), 0) AS tu_count
            FROM subjects sb
            LEFT JOIN scores sc ON sc.subject_id = sb.id
            WHERE sb.session_id = ?
            GROUP BY sb.id
            ORDER BY
                CASE sb.grade_level WHEN 'X' THEN 1 WHEN 'XI' THEN 2 ELSE 3 END,
                sb.sort_order,
                sb.id
            """,
            (session_id,),
        ).fetchall()

    return [
        SubjectOut(
            id=int(r["id"]),
            session_id=int(r["session_id"]),
            grade_level=r["grade_level"],
            canonical_key=str(r["canonical_key"]),
            display_name=str(r["display_name"]),
            sort_order=int(r["sort_order"]),
            scored_count=int(r["scored_count"]),
            tu_count=int(r["tu_count"]),
        )
        for r in rows
    ]


@router.post("/{session_id}/subjects", response_model=SubjectOut, status_code=201)
def create_subject(
    session_id: int,
    body: SubjectCreateRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> SubjectOut:
    ensure_session_unlocked(conn, session_id)
    display_name = normalize_whitespace(body.display_name)
    canonical_key = normalize_subject_key(display_name)
    if not canonical_key:
        raise HTTPException(status_code=400, detail="Nama kolom tidak boleh kosong.")

    with transaction(conn):
        existing = conn.execute(
            "SELECT display_name FROM subjects WHERE session_id = ? AND grade_level = ? AND canonical_key = ?",
            (session_id, body.grade_level, canonical_key),
        ).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail=f"Kolom '{existing['display_name']}' sudah ada di KELAS {body.grade_level}.",
            )
        next_order = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM subjects WHERE session_id = ? AND grade_level = ?",
            (session_id, body.grade_level),
        ).fetchone()[0]
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        cursor = conn.execute(
            "INSERT INTO subjects (session_id, grade_level, canonical_key, display_name, sort_order, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, body.grade_level, canonical_key, display_name, next_order, now),
        )

    return SubjectOut(
        id=int(cursor.lastrowid),
        session_id=session_id,
        grade_level=body.grade_level,
        canonical_key=canonical_key,
        display_name=display_name,
        sort_order=int(next_order),
    )


@router.patch("/{session_id}/subjects/{subject_id}", response_model=SubjectOut)
def rename_subject(
    session_id: int,
    subject_id: int,
    body: SubjectRenameRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> SubjectOut:
    ensure_session_unlocked(conn, session_id)
    subj = conn.execute(
        "SELECT * FROM subjects WHERE id = ? AND session_id = ?",
        (subject_id, session_id),
    ).fetchone()
    if subj is None:
        raise HTTPException(status_code=404, detail=f"Mapel ID {subject_id} tidak ditemukan.")

    new_display = normalize_whitespace(body.display_name)
    new_key = normalize_subject_key(new_display)
    if not new_key:
        raise HTTPException(status_code=400, detail="Nama mapel tidak boleh kosong.")

    with transaction(conn):
        conn.execute(
            "UPDATE subjects SET display_name = ?, canonical_key = ? WHERE id = ?",
            (new_display, new_key, subject_id),
        )

    updated = conn.execute("SELECT * FROM subjects WHERE id = ?", (subject_id,)).fetchone()
    counts = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN status = 'SCORED' THEN 1 ELSE 0 END), 0) AS scored_count,
            COALESCE(SUM(CASE WHEN status = 'TU' THEN 1 ELSE 0 END), 0) AS tu_count
        FROM scores WHERE subject_id = ?
        """,
        (subject_id,),
    ).fetchone()
    return SubjectOut(
        id=int(updated["id"]),
        session_id=int(updated["session_id"]),
        grade_level=updated["grade_level"],
        canonical_key=str(updated["canonical_key"]),
        display_name=str(updated["display_name"]),
        sort_order=int(updated["sort_order"]),
        scored_count=int(counts["scored_count"]),
        tu_count=int(counts["tu_count"]),
    )


@router.post("/{session_id}/subjects/reorder")
def reorder_subjects(
    session_id: int,
    body: SubjectReorderRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, object]:
    ensure_session_unlocked(conn, session_id)
    existing_ids = {
        int(r[0])
        for r in conn.execute(
            "SELECT id FROM subjects WHERE session_id = ? AND grade_level = ?",
            (session_id, body.grade_level),
        ).fetchall()
    }
    if set(body.subject_ids) != existing_ids or len(body.subject_ids) != len(existing_ids):
        raise HTTPException(
            status_code=400,
            detail="Daftar subject_ids harus mencakup seluruh mapel pada tingkat tersebut tanpa duplikat.",
        )

    with transaction(conn):
        for order_idx, subj_id in enumerate(body.subject_ids, start=1):
            conn.execute(
                "UPDATE subjects SET sort_order = ? WHERE id = ? AND session_id = ?",
                (order_idx, subj_id, session_id),
            )
    return {"reordered": True, "grade_level": body.grade_level, "count": len(body.subject_ids)}


@router.get("/{session_id}/aliases", response_model=list[SubjectAliasOut])
def list_aliases(
    session_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> list[SubjectAliasOut]:
    ensure_session_exists(conn, session_id)
    rows = conn.execute(
        """
        SELECT a.id, a.session_id, a.grade_level, a.raw_name_norm, a.subject_id,
               sb.display_name AS subject_display_name
        FROM subject_aliases a
        JOIN subjects sb ON sb.id = a.subject_id
        WHERE a.session_id = ?
        ORDER BY
            CASE a.grade_level WHEN 'X' THEN 1 WHEN 'XI' THEN 2 ELSE 3 END,
            a.raw_name_norm
        """,
        (session_id,),
    ).fetchall()
    return [
        SubjectAliasOut(
            id=int(r["id"]),
            session_id=int(r["session_id"]),
            grade_level=r["grade_level"],
            raw_name_norm=str(r["raw_name_norm"]),
            subject_id=int(r["subject_id"]),
            subject_display_name=str(r["subject_display_name"]),
        )
        for r in rows
    ]


@router.delete("/{session_id}/aliases/{alias_id}")
def delete_alias(
    session_id: int,
    alias_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, object]:
    ensure_session_unlocked(conn, session_id)
    with transaction(conn):
        cur = conn.execute(
            "DELETE FROM subject_aliases WHERE id = ? AND session_id = ?",
            (alias_id, session_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"Alias ID {alias_id} tidak ditemukan.")
    return {"deleted": True, "alias_id": alias_id}
