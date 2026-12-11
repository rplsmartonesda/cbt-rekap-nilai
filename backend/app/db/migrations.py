"""Versioned SQLite schema migrations for CBT Rekap Nilai."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.db.connection import open_db

SCHEMA_VERSION = 7

MIGRATION_V1_SQL = """
-- 1. Sesi / Event Ujian (mis. "PAS Ganjil 26/27")
CREATE TABLE IF NOT EXISTS exam_sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    academic_year   TEXT,
    semester        TEXT,
    is_active       INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1)),
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

-- 2. Master Siswa per Sesi (class_name bersih untuk kesiapan Fase 2 Rekap Guru)
CREATE TABLE IF NOT EXISTS students (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id       INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    grade_level      TEXT NOT NULL CHECK (grade_level IN ('X', 'XI', 'XII')),
    participant_code TEXT NOT NULL,
    full_name        TEXT NOT NULL,
    full_name_norm   TEXT NOT NULL,
    class_label_raw  TEXT NOT NULL,
    class_name       TEXT NOT NULL,
    exam_shift       TEXT,
    sort_order       INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL,
    UNIQUE (session_id, grade_level, participant_code)
);
CREATE INDEX IF NOT EXISTS idx_students_session_grade
    ON students(session_id, grade_level, sort_order);
CREATE INDEX IF NOT EXISTS idx_students_name_norm
    ON students(session_id, grade_level, full_name_norm);
CREATE INDEX IF NOT EXISTS idx_students_class_name
    ON students(session_id, grade_level, class_name);

-- 3. Daftar Mapel per Sesi & Tingkat
CREATE TABLE IF NOT EXISTS subjects (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    grade_level     TEXT NOT NULL CHECK (grade_level IN ('X', 'XI', 'XII')),
    canonical_key   TEXT NOT NULL,
    display_name    TEXT NOT NULL,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    UNIQUE (session_id, grade_level, canonical_key)
);
CREATE INDEX IF NOT EXISTS idx_subjects_session_grade
    ON subjects(session_id, grade_level, sort_order);

-- 4. Alias Nama Mapel (memetakan variasi nama .xls ke mapel sesi secara otomatis)
CREATE TABLE IF NOT EXISTS subject_aliases (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    grade_level     TEXT NOT NULL CHECK (grade_level IN ('X', 'XI', 'XII')),
    raw_name_norm   TEXT NOT NULL,
    subject_id      INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    UNIQUE (session_id, grade_level, raw_name_norm)
);

-- 5. Snapshot sebelum operasi merge / import (didefinisikan sebelum import_batches agar FK bersih)
CREATE TABLE IF NOT EXISTS snapshots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    label           TEXT NOT NULL,
    payload_gzip    BLOB NOT NULL,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snapshots_session
    ON snapshots(session_id, created_at DESC);

-- 6. Audit Log Batch Import (.xls CBT maupun Master .xlsx)
CREATE TABLE IF NOT EXISTS import_batches (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id        INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    batch_type        TEXT NOT NULL CHECK (batch_type IN ('CBT_XLS', 'MASTER_XLSX')),
    snapshot_id       INTEGER REFERENCES snapshots(id) ON DELETE SET NULL,
    file_count        INTEGER NOT NULL DEFAULT 0,
    matched_count     INTEGER NOT NULL DEFAULT 0,
    updated_followup  INTEGER NOT NULL DEFAULT 0,
    preserved_count   INTEGER NOT NULL DEFAULT 0,
    new_tu_count      INTEGER NOT NULL DEFAULT 0,
    unmatched_count   INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_import_batches_session
    ON import_batches(session_id, created_at DESC);

CREATE TABLE IF NOT EXISTS import_batch_files (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id          INTEGER NOT NULL REFERENCES import_batches(id) ON DELETE CASCADE,
    filename          TEXT NOT NULL,
    detected_grade    TEXT CHECK (detected_grade IN ('X', 'XI', 'XII')),
    detected_subject  TEXT,
    mapped_subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
    cbt_exported_at   TEXT,
    summary_json      TEXT NOT NULL
);

-- 7. Nilai Real (Non-Destruktif; 3-state: tidak ada baris = kosong, TU = NULL, SCORED = Decimal TEXT)
CREATE TABLE IF NOT EXISTS scores (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    student_id      INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    subject_id      INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    status          TEXT NOT NULL CHECK (status IN ('SCORED', 'TU')),
    score_real      TEXT,
    source_type     TEXT NOT NULL DEFAULT 'CBT_XLS'
                    CHECK (source_type IN ('CBT_XLS', 'MASTER_IMPORT', 'MANUAL')),
    last_batch_id   INTEGER REFERENCES import_batches(id) ON DELETE SET NULL,
    updated_at      TEXT NOT NULL,
    UNIQUE (student_id, subject_id),
    CHECK (
        (status = 'TU'     AND score_real IS NULL) OR
        (status = 'SCORED' AND score_real IS NOT NULL)
    )
);
CREATE INDEX IF NOT EXISTS idx_scores_session_subject
    ON scores(session_id, subject_id);
CREATE INDEX IF NOT EXISTS idx_scores_student
    ON scores(student_id);

-- 8. Aturan Konversi Nilai (Hierarki: SUBJECT > GRADE > GLOBAL, unik per scope)
CREATE TABLE IF NOT EXISTS conversion_rules (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id        INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    scope             TEXT NOT NULL CHECK (scope IN ('GLOBAL', 'GRADE', 'SUBJECT')),
    grade_level       TEXT CHECK (grade_level IN ('X', 'XI', 'XII')),
    subject_id        INTEGER REFERENCES subjects(id) ON DELETE CASCADE,
    mode              TEXT NOT NULL CHECK (mode IN ('REAL', 'CLAMP', 'LINEAR')),
    min_target        TEXT,
    max_target        TEXT,
    min_real_override TEXT,
    max_real_override TEXT,
    decimal_places    INTEGER NOT NULL DEFAULT 0 CHECK (decimal_places BETWEEN 0 AND 2),
    zero_as_tu        INTEGER NOT NULL DEFAULT 0 CHECK (zero_as_tu IN (0, 1)),
    updated_at        TEXT NOT NULL,
    CHECK (
        (scope = 'GLOBAL'  AND grade_level IS NULL     AND subject_id IS NULL) OR
        (scope = 'GRADE'   AND grade_level IS NOT NULL AND subject_id IS NULL) OR
        (scope = 'SUBJECT' AND subject_id IS NOT NULL)
    )
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_conv_global
    ON conversion_rules(session_id)
    WHERE scope = 'GLOBAL';
CREATE UNIQUE INDEX IF NOT EXISTS uq_conv_grade
    ON conversion_rules(session_id, grade_level)
    WHERE scope = 'GRADE';
CREATE UNIQUE INDEX IF NOT EXISTS uq_conv_subject
    ON conversion_rules(session_id, subject_id)
    WHERE scope = 'SUBJECT';
"""

MIGRATIONS: list[tuple[int, str]] = [
    (1, MIGRATION_V1_SQL),
]


def _apply_migration_v2(conn: sqlite3.Connection) -> None:
    """Non-destructively add `is_locked` and `locked_at` to `exam_sessions` (idempotent)."""
    existing_cols = {
        str(row[1])
        for row in conn.execute("PRAGMA table_info(exam_sessions);").fetchall()
    }
    if "is_locked" not in existing_cols:
        conn.execute(
            "ALTER TABLE exam_sessions "
            "ADD COLUMN is_locked INTEGER NOT NULL DEFAULT 0 CHECK (is_locked IN (0, 1));"
        )
    if "locked_at" not in existing_cols:
        conn.execute("ALTER TABLE exam_sessions ADD COLUMN locked_at TEXT;")


MIGRATION_V3_SQL = """
-- 9. Riwayat Export Excel (.xlsx) permanen per sesi
CREATE TABLE IF NOT EXISTS export_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    export_mode TEXT NOT NULL CHECK (export_mode IN ('CONVERTED', 'REAL', 'BOTH')),
    filename    TEXT NOT NULL,
    saved_path  TEXT,
    sheet_names TEXT NOT NULL,
    bytes_size  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_export_logs_session
    ON export_logs(session_id, created_at DESC, id DESC);
"""


MIGRATION_V5_SQL = """
CREATE TABLE IF NOT EXISTS recap_row_styles (
    session_id INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    background_color TEXT,
    text_color TEXT,
    bold INTEGER,
    PRIMARY KEY (session_id, student_id)
);
CREATE TABLE IF NOT EXISTS recap_column_styles (
    session_id INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    background_color TEXT,
    text_color TEXT,
    bold INTEGER,
    PRIMARY KEY (session_id, subject_id)
);
CREATE TABLE IF NOT EXISTS recap_cell_styles (
    session_id INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    background_color TEXT,
    text_color TEXT,
    bold INTEGER,
    PRIMARY KEY (session_id, student_id, subject_id)
);
"""


MIGRATION_V6_SQL = """
CREATE TABLE IF NOT EXISTS attendance_workbooks (
    session_id INTEGER PRIMARY KEY REFERENCES exam_sessions(id) ON DELETE CASCADE,
    revision TEXT NOT NULL,
    filename TEXT NOT NULL,
    records_json TEXT NOT NULL,
    uploaded_at TEXT NOT NULL
);
"""


MIGRATION_V7_SQL = """
BEGIN IMMEDIATE;
ALTER TABLE export_logs RENAME TO export_logs_previous;
CREATE TABLE export_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    export_mode TEXT NOT NULL CHECK (export_mode IN ('CONVERTED', 'REAL', 'BOTH', 'TU_ONLY')),
    filename    TEXT NOT NULL,
    saved_path  TEXT,
    sheet_names TEXT NOT NULL,
    bytes_size  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);
INSERT INTO export_logs (id, session_id, export_mode, filename, saved_path, sheet_names, bytes_size, created_at)
    SELECT id, session_id, export_mode, filename, saved_path, sheet_names, bytes_size, created_at
    FROM export_logs_previous;
DROP TABLE export_logs_previous;
CREATE INDEX idx_export_logs_session ON export_logs(session_id, created_at DESC, id DESC);
PRAGMA user_version = 7;
COMMIT;
"""


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Return the current SQLite PRAGMA user_version."""
    row = conn.execute("PRAGMA user_version;").fetchone()
    return int(row[0]) if row else 0


def run_migrations(conn: sqlite3.Connection) -> int:
    """Apply pending SQLite migrations idempotently and return final schema version."""
    current = get_schema_version(conn)
    for version, sql in MIGRATIONS:
        if version > current:
            conn.executescript(sql)
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute(f"PRAGMA user_version = {version};")
            conn.commit()
            current = version

    if current < 2:
        _apply_migration_v2(conn)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA user_version = 2;")
        conn.commit()
        current = 2

    if current < 3:
        conn.executescript(MIGRATION_V3_SQL)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA user_version = 3;")
        conn.commit()
        current = 3

    if current < 4:
        from app.services.religion_subjects import consolidate_religion_subjects

        session_ids = [int(row[0]) for row in conn.execute("SELECT id FROM exam_sessions").fetchall()]
        for session_id in session_ids:
            consolidate_religion_subjects(conn, session_id)
        conn.execute("PRAGMA user_version = 4;")
        conn.commit()
        current = 4

    if current < 5:
        conn.executescript(MIGRATION_V5_SQL)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA user_version = 5;")
        conn.commit()
        current = 5

    if current < 6:
        conn.executescript(MIGRATION_V6_SQL)
        conn.execute("PRAGMA user_version = 6;")
        conn.commit()
        current = 6

    if current < 7:
        conn.executescript(MIGRATION_V7_SQL)
        current = 7

    return current


def init_db(db_path: Path | str | None = None) -> int:
    """Initialize and migrate the database at `db_path`."""
    with open_db(db_path) as conn:
        return run_migrations(conn)
