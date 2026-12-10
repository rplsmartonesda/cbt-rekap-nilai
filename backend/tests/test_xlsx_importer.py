"""Tests for Master `.xlsx` workbook parser & database importer."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from io import BytesIO

import openpyxl

from app.services.xlsx_importer import commit_master_import, parse_master_xlsx


def test_master_preserves_displayed_name_and_class_spacing() -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "KELAS X"
    ws.append(["No", "Kode Peserta", "Nama Lengkap", "Kelas", "Nilai"])
    ws.append([None, None, None, None, "INDONESIA"])
    ws.append([1, 20261487, "EXXEL GALIH  RIZKY", "X TITL  2 / Sesi - 1", 84])
    content = BytesIO()
    wb.save(content)
    wb.close()

    parsed = parse_master_xlsx(content.getvalue())
    student = parsed.get_sheet("X").students[0]
    assert student.full_name == "EXXEL GALIH  RIZKY"
    assert student.class_label_raw == "X TITL  2 / Sesi - 1"
    assert student.full_name_norm == "EXXEL GALIH RIZKY"


def test_parse_sample_master_xlsx(sample_data_dir: Path) -> None:
    path = sample_data_dir / "DAFTAR NILAI UJIAN PAS GANJIL 2627.xlsx"
    parsed = parse_master_xlsx(path)

    assert [s.grade_level for s in parsed.sheets] == ["X", "XI", "XII"]

    sheet_x = parsed.get_sheet("X")
    sheet_xi = parsed.get_sheet("XI")
    sheet_xii = parsed.get_sheet("XII")
    assert sheet_x is not None and sheet_xi is not None and sheet_xii is not None

    # Exact student & subject counts (trailing empty row 507 in XI skipped)
    assert len(sheet_x.students) == 554
    assert len(sheet_x.subjects) == 13
    assert len(sheet_xi.students) == 504
    assert len(sheet_xi.subjects) == 23
    assert len(sheet_xii.students) == 574
    assert len(sheet_xii.subjects) == 18

    # Header trimming: 'INGGRIS ' -> 'INGGRIS' in KELAS XI
    assert ("INGGRIS ", "INGGRIS") in sheet_xi.trimmed_headers
    assert any(s.display_name == "INGGRIS" and s.canonical_key == "INGGRIS" for s in sheet_xi.subjects)

    # Whitespace-only score cell (' ') in KELAS XII treated as genuinely empty, not TU
    assert sheet_xii.whitespace_score_cells >= 1

    # Anomaly detection: 460 corrupted non-numeric participant codes in KELAS XI
    xi_code_anomalies = [a for a in sheet_xi.anomalies if a.kind == "ANOMALOUS_PARTICIPANT_CODE"]
    xi_class_anomalies = [a for a in sheet_xi.anomalies if a.kind == "ANOMALOUS_CLASS_NAME"]
    assert len(xi_code_anomalies) == 460
    assert any(a.value == "2026TU942" for a in xi_code_anomalies)
    assert any(a.value == "2026TU95TU" for a in xi_code_anomalies)
    assert len(xi_class_anomalies) > 0
    assert any("TITL TU" in a.value for a in xi_class_anomalies)

    # KELAS X & XII have zero anomalous participant codes
    assert [a for a in sheet_x.anomalies if a.kind == "ANOMALOUS_PARTICIPANT_CODE"] == []
    assert [a for a in sheet_xii.anomalies if a.kind == "ANOMALOUS_PARTICIPANT_CODE"] == []

    # 3-state verification on X RPL student: takes PPLG (M), does NOT take DT. MESIN (Q)
    first_x = sheet_x.students[0]
    assert first_x.participant_code == "20261424"
    assert "PPLG" in first_x.scores
    assert "DT. MESIN" not in first_x.scores


def test_commit_master_import_structure_only_and_with_scores(
    db_conn: sqlite3.Connection,
    sample_data_dir: Path,
) -> None:
    path = sample_data_dir / "DAFTAR NILAI UJIAN PAS GANJIL 2627.xlsx"
    parsed = parse_master_xlsx(path)
    now = "2026-12-09T12:00:00+00:00"

    # Session 1: default include_scores=False (roster + subjects only)
    s1 = int(
        db_conn.execute(
            "INSERT INTO exam_sessions (name, academic_year, semester, is_active, created_at, updated_at) "
            "VALUES ('PAS Default', '2026/2027', 'Ganjil', 1, ?, ?)",
            (now, now),
        ).lastrowid
    )
    db_conn.commit()

    res1 = commit_master_import(db_conn, s1, parsed, include_scores=False)
    assert res1["students_imported"] == 554 + 504 + 574
    assert res1["subjects_imported"] == 13 + 23 + 18
    assert res1["scores_imported"] == 0
    assert res1["tu_imported"] == 0
    assert db_conn.execute("SELECT COUNT(*) FROM scores WHERE session_id = ?", (s1,)).fetchone()[0] == 0

    # Session 2: include_scores=True -> stored with source_type='MASTER_IMPORT'
    s2 = int(
        db_conn.execute(
            "INSERT INTO exam_sessions (name, academic_year, semester, is_active, created_at, updated_at) "
            "VALUES ('PAS With Scores', '2026/2027', 'Ganjil', 0, ?, ?)",
            (now, now),
        ).lastrowid
    )
    db_conn.commit()

    res2 = commit_master_import(db_conn, s2, parsed, include_scores=True)
    assert res2["scores_imported"] > 0
    assert res2["tu_imported"] > 0
    distinct_sources = {
        r[0]
        for r in db_conn.execute(
            "SELECT DISTINCT source_type FROM scores WHERE session_id = ?", (s2,)
        ).fetchall()
    }
    assert distinct_sources == {"MASTER_IMPORT"}

    # Verify non-taken subject remains absent (NOT TU) in scores table
    stu = db_conn.execute(
        "SELECT id FROM students WHERE session_id = ? AND participant_code = '20261424'",
        (s2,),
    ).fetchone()
    subj_mesin = db_conn.execute(
        "SELECT id FROM subjects WHERE session_id = ? AND grade_level = 'X' AND canonical_key = 'DT. MESIN'",
        (s2,),
    ).fetchone()
    assert (
        db_conn.execute(
            "SELECT 1 FROM scores WHERE student_id = ? AND subject_id = ?",
            (stu["id"], subj_mesin["id"]),
        ).fetchone()
        is None
    )
