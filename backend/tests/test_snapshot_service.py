"""Unit tests for Snapshot & Undo Service (atomic restore, FK cascade protection, safety snapshot)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.services.conversion import list_conversion_rules, upsert_conversion_rule
from app.services.merge_engine import commit_merge
from app.services.snapshot_service import create_snapshot, list_snapshots, restore_snapshot
from app.services.xls_parser import parse_cbt_xls
from app.services.xlsx_importer import commit_master_import, parse_master_xlsx


def test_snapshot_restore_preserves_conversion_rules_and_audit_history(
    db_conn: sqlite3.Connection, sample_data_dir: Path
) -> None:
    now = "2026-12-09T12:00:00+00:00"
    session_id = int(
        db_conn.execute(
            "INSERT INTO exam_sessions (name, academic_year, semester, is_active, created_at, updated_at) "
            "VALUES ('PAS Snapshot Test', '2026/2027', 'Ganjil', 1, ?, ?)",
            (now, now),
        ).lastrowid
    )
    db_conn.commit()

    # 1. Import Master .xlsx (roster + subjects)
    master = parse_master_xlsx(sample_data_dir / "DAFTAR NILAI UJIAN PAS GANJIL 2627.xlsx")
    commit_master_import(db_conn, session_id, master, include_scores=False)

    indo_x = db_conn.execute(
        "SELECT id FROM subjects WHERE session_id = ? AND grade_level = 'X' AND canonical_key = 'INDONESIA'",
        (session_id,),
    ).fetchone()
    indo_x_id = int(indo_x["id"])

    # 2. Configure GLOBAL, GRADE X, and SUBJECT (X:INDONESIA) conversion rules
    upsert_conversion_rule(db_conn, session_id, scope="GLOBAL", mode="REAL", decimal_places=0)
    upsert_conversion_rule(
        db_conn, session_id, scope="GRADE", grade_level="X", mode="LINEAR", min_target=80, max_target=90
    )
    upsert_conversion_rule(
        db_conn, session_id, scope="SUBJECT", subject_id=indo_x_id, mode="LINEAR", min_target=80, max_target=86, zero_as_tu=True
    )

    # 3. Merge B. Indonesia X (auto-creates snapshot of pre-merge empty-score state)
    xls_x = parse_cbt_xls(sample_data_dir / "Daftar Nilai Ujian B. Indonesia X 07122026 152901.xls")
    merge_res = commit_merge(db_conn, session_id, [xls_x])
    assert merge_res.snapshot_id is not None
    assert db_conn.execute("SELECT COUNT(*) FROM scores WHERE session_id = ?", (session_id,)).fetchone()[0] == 554

    # Verify batches before restore (1 MASTER_XLSX + 1 CBT_XLS = 2)
    batches_before = db_conn.execute(
        "SELECT COUNT(*) FROM import_batches WHERE session_id = ?", (session_id,)
    ).fetchone()[0]
    assert batches_before == 2

    # 4. Restore snapshot taken right before merge (Undo!)
    restore_info = restore_snapshot(
        db_conn, session_id, merge_res.snapshot_id, create_safety_snapshot=True
    )
    assert restore_info["safety_snapshot_id"] is not None
    assert restore_info["scores_restored"] == 0
    assert restore_info["conversion_rules_kept"] == 3

    # Scores rolled back to 0, students & subjects intact with original IDs!
    assert db_conn.execute("SELECT COUNT(*) FROM scores WHERE session_id = ?", (session_id,)).fetchone()[0] == 0
    assert db_conn.execute("SELECT COUNT(*) FROM students WHERE session_id = ?", (session_id,)).fetchone()[0] == 1632
    assert (
        db_conn.execute("SELECT id FROM subjects WHERE id = ?", (indo_x_id,)).fetchone()
        is not None
    )

    # KRITIS: All 3 conversion_rules survived (NOT deleted by ON DELETE CASCADE!)
    rules_after = list_conversion_rules(db_conn, session_id)
    assert len(rules_after) == 3
    assert any(r.scope == "SUBJECT" and r.subject_id == indo_x_id for r in rules_after)

    # KRITIS: Audit history (import_batches) preserved intact
    batches_after = db_conn.execute(
        "SELECT COUNT(*) FROM import_batches WHERE session_id = ?", (session_id,)
    ).fetchone()[0]
    assert batches_after == batches_before

    # 5. Redo via safety snapshot -> brings all 554 scores right back!
    redo_info = restore_snapshot(
        db_conn, session_id, int(restore_info["safety_snapshot_id"]), create_safety_snapshot=False
    )
    assert redo_info["scores_restored"] == 554
    assert db_conn.execute("SELECT COUNT(*) FROM scores WHERE session_id = ?", (session_id,)).fetchone()[0] == 554


def test_list_snapshots_and_master_import_auto_snapshot_when_session_has_data(
    db_conn: sqlite3.Connection, sample_data_dir: Path
) -> None:
    now = "2026-12-09T12:00:00+00:00"
    session_id = int(
        db_conn.execute(
            "INSERT INTO exam_sessions (name, academic_year, semester, is_active, created_at, updated_at) "
            "VALUES ('PAS Master Reimport', '2026/2027', 'Ganjil', 1, ?, ?)",
            (now, now),
        ).lastrowid
    )
    db_conn.commit()

    master = parse_master_xlsx(sample_data_dir / "DAFTAR NILAI UJIAN PAS GANJIL 2627.xlsx")
    # First import into empty session -> no snapshot needed
    r1 = commit_master_import(db_conn, session_id, master, include_scores=False)
    assert r1["snapshot_id"] is None

    # Second import into populated session -> auto-creates snapshot!
    r2 = commit_master_import(db_conn, session_id, master, include_scores=False)
    assert r2["snapshot_id"] is not None

    manual_snap_id = create_snapshot(db_conn, session_id, "Manual checkpoint")
    snaps = list_snapshots(db_conn, session_id)
    assert len(snaps) == 2
    assert snaps[0].id == manual_snap_id
    assert snaps[0].payload_bytes > 0
