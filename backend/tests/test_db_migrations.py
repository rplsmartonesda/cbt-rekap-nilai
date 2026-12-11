"""Tests for runtime config, SQLite migrations, and relational constraints."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

from app import config
from app.db.migrations import SCHEMA_VERSION, get_schema_version, run_migrations


def _seed_session_student_subject(conn: sqlite3.Connection) -> tuple[int, int, int]:
    now = "2026-12-09T12:00:00+00:00"
    cur = conn.execute(
        "INSERT INTO exam_sessions (name, academic_year, semester, is_active, created_at, updated_at) "
        "VALUES (?, ?, ?, 1, ?, ?)",
        ("PAS Ganjil 26/27", "2026/2027", "Ganjil", now, now),
    )
    session_id = int(cur.lastrowid)

    cur = conn.execute(
        "INSERT INTO students (session_id, grade_level, participant_code, full_name, full_name_norm, "
        "class_label_raw, class_name, exam_shift, sort_order, created_at) "
        "VALUES (?, 'X', '20261424', 'ACHMAD NURCAHYO', 'ACHMAD NURCAHYO', 'X RPL / Sesi - 1', 'X RPL', 'Sesi - 1', 1, ?)",
        (session_id, now),
    )
    student_id = int(cur.lastrowid)

    cur = conn.execute(
        "INSERT INTO subjects (session_id, grade_level, canonical_key, display_name, sort_order, created_at) "
        "VALUES (?, 'X', 'INDONESIA', 'INDONESIA', 1, ?)",
        (session_id, now),
    )
    subject_id = int(cur.lastrowid)
    conn.commit()
    return session_id, student_id, subject_id


def test_migrations_idempotent_and_tables_exist(db_conn: sqlite3.Connection) -> None:
    assert get_schema_version(db_conn) == SCHEMA_VERSION
    # Running migrations again should be a clean no-op
    assert run_migrations(db_conn) == SCHEMA_VERSION

    fk_status = db_conn.execute("PRAGMA foreign_keys;").fetchone()[0]
    assert fk_status == 1

    tables = {
        row[0]
        for row in db_conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%';"
        ).fetchall()
    }
    expected = {
        "exam_sessions",
        "students",
        "subjects",
        "subject_aliases",
        "snapshots",
        "import_batches",
        "import_batch_files",
        "scores",
        "conversion_rules",
        "export_logs",
        "recap_row_styles",
        "recap_column_styles",
        "recap_cell_styles",
        "attendance_workbooks",
    }
    assert expected.issubset(tables)


def test_scores_three_state_constraints(db_conn: sqlite3.Connection) -> None:
    session_id, student_id, subject_id = _seed_session_student_subject(db_conn)
    now = "2026-12-09T12:00:00+00:00"

    # Invalid: TU with non-null score_real
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO scores (session_id, student_id, subject_id, status, score_real, updated_at) "
            "VALUES (?, ?, ?, 'TU', '75', ?)",
            (session_id, student_id, subject_id, now),
        )

    # Invalid: SCORED with null score_real
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO scores (session_id, student_id, subject_id, status, score_real, updated_at) "
            "VALUES (?, ?, ?, 'SCORED', NULL, ?)",
            (session_id, student_id, subject_id, now),
        )

    # Valid: TU with NULL score_real
    db_conn.execute(
        "INSERT INTO scores (session_id, student_id, subject_id, status, score_real, updated_at) "
        "VALUES (?, ?, ?, 'TU', NULL, ?)",
        (session_id, student_id, subject_id, now),
    )

    # Duplicate (student_id, subject_id) must fail
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO scores (session_id, student_id, subject_id, status, score_real, updated_at) "
            "VALUES (?, ?, ?, 'SCORED', '80.5', ?)",
            (session_id, student_id, subject_id, now),
        )

    # Update TU -> SCORED succeeds cleanly
    db_conn.execute(
        "UPDATE scores SET status = 'SCORED', score_real = '72.5' WHERE student_id = ? AND subject_id = ?",
        (student_id, subject_id),
    )
    row = db_conn.execute(
        "SELECT status, score_real, source_type FROM scores WHERE student_id = ? AND subject_id = ?",
        (student_id, subject_id),
    ).fetchone()
    assert row["status"] == "SCORED"
    assert row["score_real"] == "72.5"
    assert row["source_type"] == "CBT_XLS"


def test_conversion_rules_scope_checks_and_partial_uniques(db_conn: sqlite3.Connection) -> None:
    session_id, _, subject_id = _seed_session_student_subject(db_conn)
    now = "2026-12-09T12:00:00+00:00"

    # Scope CHECK failures
    with pytest.raises(sqlite3.IntegrityError):
        # GLOBAL cannot set grade_level
        db_conn.execute(
            "INSERT INTO conversion_rules (session_id, scope, grade_level, subject_id, mode, updated_at) "
            "VALUES (?, 'GLOBAL', 'X', NULL, 'REAL', ?)",
            (session_id, now),
        )

    with pytest.raises(sqlite3.IntegrityError):
        # GRADE requires grade_level
        db_conn.execute(
            "INSERT INTO conversion_rules (session_id, scope, grade_level, subject_id, mode, updated_at) "
            "VALUES (?, 'GRADE', NULL, NULL, 'CLAMP', ?)",
            (session_id, now),
        )

    with pytest.raises(sqlite3.IntegrityError):
        # GRADE cannot set subject_id
        db_conn.execute(
            "INSERT INTO conversion_rules (session_id, scope, grade_level, subject_id, mode, updated_at) "
            "VALUES (?, 'GRADE', 'X', ?, 'CLAMP', ?)",
            (session_id, subject_id, now),
        )

    with pytest.raises(sqlite3.IntegrityError):
        # SUBJECT requires subject_id
        db_conn.execute(
            "INSERT INTO conversion_rules (session_id, scope, grade_level, subject_id, mode, updated_at) "
            "VALUES (?, 'SUBJECT', 'X', NULL, 'LINEAR', ?)",
            (session_id, now),
        )

    # Valid GLOBAL, GRADE (X & XI), and SUBJECT rules
    db_conn.execute(
        "INSERT INTO conversion_rules (session_id, scope, grade_level, subject_id, mode, updated_at) "
        "VALUES (?, 'GLOBAL', NULL, NULL, 'REAL', ?)",
        (session_id, now),
    )
    db_conn.execute(
        "INSERT INTO conversion_rules (session_id, scope, grade_level, subject_id, mode, min_target, max_target, updated_at) "
        "VALUES (?, 'GRADE', 'X', NULL, 'LINEAR', '80', '90', ?)",
        (session_id, now),
    )
    db_conn.execute(
        "INSERT INTO conversion_rules (session_id, scope, grade_level, subject_id, mode, min_target, max_target, updated_at) "
        "VALUES (?, 'GRADE', 'XI', NULL, 'LINEAR', '84', '90', ?)",
        (session_id, now),
    )
    db_conn.execute(
        "INSERT INTO conversion_rules (session_id, scope, grade_level, subject_id, mode, min_target, max_target, zero_as_tu, updated_at) "
        "VALUES (?, 'SUBJECT', 'X', ?, 'LINEAR', '80', '86', 1, ?)",
        (session_id, subject_id, now),
    )

    # Partial unique index enforcement
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO conversion_rules (session_id, scope, grade_level, subject_id, mode, updated_at) "
            "VALUES (?, 'GLOBAL', NULL, NULL, 'CLAMP', ?)",
            (session_id, now),
        )
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO conversion_rules (session_id, scope, grade_level, subject_id, mode, updated_at) "
            "VALUES (?, 'GRADE', 'X', NULL, 'CLAMP', ?)",
            (session_id, now),
        )
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO conversion_rules (session_id, scope, grade_level, subject_id, mode, updated_at) "
            "VALUES (?, 'SUBJECT', 'X', ?, 'REAL', ?)",
            (session_id, subject_id, now),
        )


def test_session_delete_cascades_children(db_conn: sqlite3.Connection) -> None:
    session_id, student_id, subject_id = _seed_session_student_subject(db_conn)
    now = "2026-12-09T12:00:00+00:00"
    db_conn.execute(
        "INSERT INTO scores (session_id, student_id, subject_id, status, score_real, updated_at) "
        "VALUES (?, ?, ?, 'SCORED', '90', ?)",
        (session_id, student_id, subject_id, now),
    )
    db_conn.execute("DELETE FROM exam_sessions WHERE id = ?", (session_id,))
    db_conn.commit()

    assert db_conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 0
    assert db_conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0] == 0
    assert db_conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0] == 0


def test_config_data_dir_resolution(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    custom = tmp_path / "custom_data"
    monkeypatch.setenv("CBT_REKAP_DATA_DIR", str(custom))
    assert config.get_data_dir() == custom
    assert config.get_db_path() == custom / config.DB_FILENAME

    monkeypatch.delenv("CBT_REKAP_DATA_DIR", raising=False)
    monkeypatch.setenv("CBT_REKAP_ENV", "production")
    monkeypatch.setattr(sys, "platform", "win32")
    fake_local = tmp_path / "LocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(fake_local))
    assert config.get_data_dir() == fake_local / config.APP_SLUG
    assert config.APP_NAME == "CBT Rekap Nilai"
    assert bool(config.APP_VERSION.strip())
