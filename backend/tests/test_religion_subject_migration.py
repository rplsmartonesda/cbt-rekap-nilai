"""Existing separate religion columns are consolidated once with an undo snapshot."""

from app.db.migrations import SCHEMA_VERSION, run_migrations
from app.services.conversion import upsert_conversion_rule


def test_migration_joins_existing_religion_columns_without_losing_scores(db_conn) -> None:
    now = "2026-12-09T12:00:00+00:00"
    session_id = int(db_conn.execute(
        "INSERT INTO exam_sessions (name, is_active, created_at, updated_at) VALUES ('Legacy Agama', 1, ?, ?)",
        (now, now),
    ).lastrowid)
    students = {}
    for code, name in (("101", "SISWA ISLAM"), ("102", "SISWA KRISTEN")):
        students[code] = int(db_conn.execute(
            "INSERT INTO students (session_id, grade_level, participant_code, full_name, full_name_norm, "
            "class_label_raw, class_name, sort_order, created_at) "
            "VALUES (?, 'X', ?, ?, ?, 'X RPL', 'X RPL', 1, ?)",
            (session_id, code, name, name, now),
        ).lastrowid)
    subjects = {}
    for order, (key, label) in enumerate((
        ("AGAMA", "AGAMA"),
        ("PEND. AGAMA & B. P. X (ISLAM)", "Pend. Agama & B. P. X (ISLAM)"),
        ("PEND. AGAMA & B. P. (KRISTEN)", "Pend. Agama & B. P. (KRISTEN)"),
    ), start=1):
        subjects[key] = int(db_conn.execute(
            "INSERT INTO subjects (session_id, grade_level, canonical_key, display_name, sort_order, created_at) "
            "VALUES (?, 'X', ?, ?, ?, ?)",
            (session_id, key, label, order, now),
        ).lastrowid)
    scores = [
        (students["101"], subjects["AGAMA"], "SCORED", "85", "MASTER_IMPORT"),
        (students["102"], subjects["AGAMA"], "SCORED", "83", "MASTER_IMPORT"),
        (students["101"], subjects["PEND. AGAMA & B. P. X (ISLAM)"], "SCORED", "91", "CBT_XLS"),
        (students["102"], subjects["PEND. AGAMA & B. P. X (ISLAM)"], "TU", None, "CBT_XLS"),
        (students["102"], subjects["PEND. AGAMA & B. P. (KRISTEN)"], "SCORED", "93", "CBT_XLS"),
    ]
    for student_id, subject_id, status, score_real, source_type in scores:
        db_conn.execute(
            "INSERT INTO scores (session_id, student_id, subject_id, status, score_real, source_type, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session_id, student_id, subject_id, status, score_real, source_type, now),
        )
    christian_id = subjects["PEND. AGAMA & B. P. (KRISTEN)"]
    db_conn.execute(
        "INSERT INTO subject_aliases (session_id, grade_level, raw_name_norm, subject_id) "
        "VALUES (?, 'X', 'PEND. AGAMA & B. P. (KRISTEN)', ?)",
        (session_id, christian_id),
    )
    db_conn.commit()
    upsert_conversion_rule(db_conn, session_id, scope="SUBJECT", subject_id=christian_id, mode="REAL")

    db_conn.execute("PRAGMA user_version = 3")
    db_conn.commit()
    assert run_migrations(db_conn) == SCHEMA_VERSION
    assert run_migrations(db_conn) == SCHEMA_VERSION
    remaining = db_conn.execute("SELECT id, canonical_key FROM subjects WHERE session_id = ?", (session_id,)).fetchall()
    assert [(row["id"], row["canonical_key"]) for row in remaining] == [(subjects["AGAMA"], "AGAMA")]
    values = {
        row["participant_code"]: (row["status"], row["score_real"], row["source_type"])
        for row in db_conn.execute(
            "SELECT st.participant_code, sc.status, sc.score_real, sc.source_type FROM scores sc "
            "JOIN students st ON st.id = sc.student_id WHERE sc.session_id = ?",
            (session_id,),
        ).fetchall()
    }
    assert values == {
        "101": ("SCORED", "91", "CBT_XLS"),
        "102": ("SCORED", "93", "CBT_XLS"),
    }
    assert db_conn.execute("SELECT COUNT(*) FROM snapshots WHERE session_id = ?", (session_id,)).fetchone()[0] == 1
    assert db_conn.execute(
        "SELECT subject_id FROM subject_aliases WHERE session_id = ?", (session_id,)
    ).fetchone()[0] == subjects["AGAMA"]
    assert db_conn.execute(
        "SELECT subject_id FROM conversion_rules WHERE session_id = ? AND scope = 'SUBJECT'", (session_id,)
    ).fetchone()[0] == subjects["AGAMA"]
