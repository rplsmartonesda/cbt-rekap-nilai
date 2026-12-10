"""Unit tests for Smart Merge Engine (preview, commit, auto-heal, susulan, conflicts)."""

from __future__ import annotations

import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest

from app.services.merge_engine import MergeOptions, commit_merge, preview_merge
from app.services.normalization import normalize_name
from app.services.xls_parser import ParsedCbtFile, ParsedCbtStudentRow, parse_cbt_xls
from app.services.xlsx_importer import commit_master_import, parse_master_xlsx


def _create_session(conn: sqlite3.Connection, name: str = "PAS Ganjil 26/27") -> int:
    now = "2026-12-09T12:00:00+00:00"
    cur = conn.execute(
        "INSERT INTO exam_sessions (name, academic_year, semester, is_active, created_at, updated_at) "
        "VALUES (?, '2026/2027', 'Ganjil', 1, ?, ?)",
        (name, now, now),
    )
    conn.commit()
    return int(cur.lastrowid)


def _make_parsed_file(
    *,
    filename: str,
    grade: str,
    subject: str,
    rows: list[tuple[str, str, str, str, Decimal | None]],
    exported_at: str | None = "2026-12-07T15:00:00",
) -> ParsedCbtFile:
    parsed_rows = []
    scored = 0
    tu = 0
    for idx, (code, name, cls, status, score) in enumerate(rows, start=1):
        if status == "SCORED":
            scored += 1
        else:
            tu += 1
        parsed_rows.append(
            ParsedCbtStudentRow(
                row_number=idx + 7,
                seq_no=idx,
                participant_code=code,
                full_name=name,
                full_name_norm=normalize_name(name),
                class_label_raw=f"{cls} / Sesi - 1",
                class_name=cls,
                exam_shift="Sesi - 1",
                grade_from_class=grade,
                status=status,  # type: ignore[arg-type]
                score_real=score,
            )
        )
    return ParsedCbtFile(
        filename=filename,
        sheet_name="Sheet1",
        title_raw=f"Daftar Nilai Ujian {subject} {grade}",
        detected_grade=grade,
        title_grade=grade,
        class_majority_grade=grade,
        detected_subject=subject,
        detected_subject_key=subject.upper(),
        cbt_exported_at=exported_at,
        cbt_exported_raw=exported_at,
        rows=parsed_rows,
        total_rows=len(parsed_rows),
        scored_count=scored,
        tu_count=tu,
    )


@pytest.mark.parametrize("christian_first", [False, True])
def test_islam_and_christian_merge_into_one_agama_column(
    db_conn: sqlite3.Connection, christian_first: bool
) -> None:
    session_id = _create_session(db_conn, f"Agama bersama {christian_first}")
    islam = _make_parsed_file(
        filename="islam.xls", grade="X", subject="Pend. Agama & B. P. X (ISLAM)",
        rows=[
            ("101", "SISWA ISLAM", "X RPL", "SCORED", Decimal("91")),
            ("102", "SISWA KRISTEN", "X RPL", "TU", None),
        ],
    )
    christian = _make_parsed_file(
        filename="kristen.xls", grade="X", subject="Pend. Agama & B. P. (KRISTEN)",
        rows=[("102", "SISWA KRISTEN", "X RPL", "SCORED", Decimal("93"))],
    )
    files = [christian, islam] if christian_first else [islam, christian]
    preview = preview_merge(db_conn, session_id, files)
    assert preview.can_commit
    assert [report.mapped_subject_name for report in preview.file_reports] == ["AGAMA", "AGAMA"]
    commit_merge(db_conn, session_id, files)
    assert db_conn.execute(
        "SELECT COUNT(*) FROM subjects WHERE session_id = ? AND grade_level = 'X'", (session_id,)
    ).fetchone()[0] == 1
    values = {
        row["participant_code"]: row["score_real"]
        for row in db_conn.execute(
            "SELECT st.participant_code, sc.score_real FROM scores sc "
            "JOIN students st ON st.id = sc.student_id WHERE sc.session_id = ?",
            (session_id,),
        ).fetchall()
    }
    assert values == {"101": "91", "102": "93"}


def test_reupload_same_rows_is_idempotent_and_newer_changed_score_replaces_old(
    db_conn: sqlite3.Connection,
) -> None:
    session_id = _create_session(db_conn, "Uji upload ulang")
    original = _make_parsed_file(
        filename="awal.xls", grade="XI", subject="MATEMATIKA",
        rows=[
            ("101", "SISWA SATU", "XI RPL", "SCORED", Decimal("80")),
            ("102", "SISWA DUA", "XI RPL", "SCORED", Decimal("85")),
        ],
    )
    commit_merge(db_conn, session_id, [original])
    repeated = commit_merge(db_conn, session_id, [original])
    assert repeated.total_unchanged == 2
    assert repeated.total_updated_score == 0
    assert db_conn.execute("SELECT COUNT(*) FROM students WHERE session_id = ?", (session_id,)).fetchone()[0] == 2
    assert db_conn.execute("SELECT COUNT(*) FROM scores WHERE session_id = ?", (session_id,)).fetchone()[0] == 2

    changed = _make_parsed_file(
        filename="revisi.xls", grade="XI", subject="MATEMATIKA",
        rows=[
            ("101", "SISWA SATU", "XI RPL", "SCORED", Decimal("91")),
            ("102", "SISWA DUA", "XI RPL", "SCORED", Decimal("85")),
        ],
        exported_at="2026-12-10T15:00:00",
    )
    result = commit_merge(db_conn, session_id, [changed])
    assert result.total_updated_score == 1
    assert result.total_unchanged == 1
    assert db_conn.execute("SELECT COUNT(*) FROM students WHERE session_id = ?", (session_id,)).fetchone()[0] == 2
    assert db_conn.execute("SELECT COUNT(*) FROM scores WHERE session_id = ?", (session_id,)).fetchone()[0] == 2
    rows = db_conn.execute(
        "SELECT st.participant_code, sc.score_real FROM scores sc "
        "JOIN students st ON st.id = sc.student_id WHERE sc.session_id = ? ORDER BY st.participant_code",
        (session_id,),
    ).fetchall()
    assert [(row["participant_code"], row["score_real"]) for row in rows] == [("101", "91"), ("102", "85")]


def test_merge_three_real_xls_into_empty_session(
    db_conn: sqlite3.Connection, sample_data_dir: Path
) -> None:
    session_id = _create_session(db_conn, "Sesi Kosong")
    files = [
        parse_cbt_xls(sample_data_dir / "Daftar Nilai Ujian B. Indonesia X 07122026 152901.xls"),
        parse_cbt_xls(sample_data_dir / "Daftar Nilai Ujian PKK XI 07122026 153024.xls"),
        parse_cbt_xls(sample_data_dir / "Daftar Nilai Ujian B. Indonesia XII 07122026 152843.xls"),
    ]

    # Dry-run preview must NOT write anything to DB
    prev = preview_merge(db_conn, session_id, files)
    assert prev.is_dry_run is True
    assert prev.can_commit is True
    assert prev.total_new_students == 554 + 504 + 574
    assert prev.total_new_scored == 501 + 447 + 532
    assert prev.total_new_tu == 53 + 57 + 42
    assert db_conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 0
    assert db_conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0] == 0

    # Commit must match preview counts 1:1 and create snapshot + audit log
    committed = commit_merge(db_conn, session_id, files)
    assert committed.is_dry_run is False
    assert committed.snapshot_id is not None
    assert committed.batch_id is not None
    assert committed.total_new_students == prev.total_new_students
    assert committed.total_new_scored == prev.total_new_scored
    assert committed.total_new_tu == prev.total_new_tu

    assert db_conn.execute("SELECT COUNT(*) FROM students WHERE session_id = ?", (session_id,)).fetchone()[0] == 1632
    assert db_conn.execute("SELECT COUNT(*) FROM subjects WHERE session_id = ?", (session_id,)).fetchone()[0] == 3
    assert db_conn.execute("SELECT COUNT(*) FROM scores WHERE session_id = ?", (session_id,)).fetchone()[0] == 1632
    assert db_conn.execute("SELECT COUNT(*) FROM import_batch_files WHERE batch_id = ?", (committed.batch_id,)).fetchone()[0] == 3


def test_merge_after_master_import_auto_maps_alias_and_auto_heals_kelas_xi(
    db_conn: sqlite3.Connection, sample_data_dir: Path
) -> None:
    session_id = _create_session(db_conn, "Sesi Dari Master")
    master = parse_master_xlsx(sample_data_dir / "DAFTAR NILAI UJIAN PAS GANJIL 2627.xlsx")
    commit_master_import(db_conn, session_id, master, include_scores=False)

    # Confirm Kelas XI has corrupted code '2026TU942' before merge
    corrupt_before = db_conn.execute(
        "SELECT participant_code, class_name FROM students "
        "WHERE session_id = ? AND grade_level = 'XI' AND participant_code = '2026TU942'",
        (session_id,),
    ).fetchone()
    assert corrupt_before is not None

    files = [
        parse_cbt_xls(sample_data_dir / "Daftar Nilai Ujian B. Indonesia X 07122026 152901.xls"),
        parse_cbt_xls(sample_data_dir / "Daftar Nilai Ujian PKK XI 07122026 153024.xls"),
        parse_cbt_xls(sample_data_dir / "Daftar Nilai Ujian B. Indonesia XII 07122026 152843.xls"),
    ]

    prev = preview_merge(db_conn, session_id, files)
    assert prev.can_commit is True

    by_grade = {r.grade_level: r for r in prev.file_reports}
    # B. Indonesia automatically mapped to existing 'INDONESIA' via DEFAULT_SUBJECT_ALIASES
    assert by_grade["X"].mapped_subject_name == "INDONESIA"
    assert by_grade["X"].subject_match_source == "default_alias"
    assert by_grade["X"].is_new_subject is False
    assert by_grade["XII"].mapped_subject_name == "INDONESIA"
    assert by_grade["XII"].subject_match_source == "default_alias"
    # PKK matched exact in Kelas XI + Auto-Heal detects all 460 corrupted codes!
    assert by_grade["XI"].mapped_subject_name == "PKK"
    assert by_grade["XI"].subject_match_source == "exact"
    assert by_grade["XI"].code_heal_count == 460

    committed = commit_merge(db_conn, session_id, files)
    assert committed.total_code_heals == 460

    # Verify '2026TU942' was healed cleanly to '20261942' & 'XI TITL TU' healed to 'XI TITL 1'
    healed_row = db_conn.execute(
        "SELECT participant_code, full_name FROM students "
        "WHERE session_id = ? AND grade_level = 'XI' AND participant_code = '20261942'",
        (session_id,),
    ).fetchone()
    assert healed_row is not None
    assert healed_row["full_name"] == "AHMAD FAKHRY HABIBULLAH"

    remaining_corrupt = db_conn.execute(
        "SELECT COUNT(*) FROM students WHERE session_id = ? AND grade_level = 'XI' AND participant_code LIKE '%TU%'",
        (session_id,),
    ).fetchone()[0]
    assert remaining_corrupt == 0

    remaining_corrupt_class = db_conn.execute(
        "SELECT COUNT(*) FROM students WHERE session_id = ? AND grade_level = 'XI' AND class_name LIKE '%TU%'",
        (session_id,),
    ).fetchone()[0]
    assert remaining_corrupt_class == 0

    # Saved alias now matches via 'saved_alias' on next upload!
    prev2 = preview_merge(db_conn, session_id, [files[0]])
    assert prev2.file_reports[0].subject_match_source == "saved_alias"
    assert prev2.file_reports[0].unchanged == 554


def test_smart_merge_susulan_preserve_old_non_subject_manual_and_ambiguous(
    db_conn: sqlite3.Connection,
) -> None:
    session_id = _create_session(db_conn, "Sesi Smart Merge")
    now = "2026-12-09T12:00:00+00:00"

    # Seed 5 students:
    # 101: RPL student (takes PPLG, initially TU -> susulan gets 88)
    # 102: RPL student (takes PPLG, initially 75 -> susulan file has blank/TU -> MUST preserve 75!)
    # 103: TPM student (does NOT take PPLG -> absent from PPLG .xls -> MUST remain empty, NOT TU!)
    # 104 & 105: Two students with IDENTICAL name "BUDI SANTOSO" -> ambiguous fallback test!
    for idx, (code, name, cls) in enumerate(
        [
            ("101", "ANDI RPL", "X RPL"),
            ("102", "CITRA RPL", "X RPL"),
            ("103", "DODI TPM", "X TPM 1"),
            ("104", "BUDI SANTOSO", "X RPL"),
            ("105", "BUDI SANTOSO", "X TKR 1"),
        ],
        start=1,
    ):
        db_conn.execute(
            "INSERT INTO students (session_id, grade_level, participant_code, full_name, full_name_norm, "
            "class_label_raw, class_name, exam_shift, sort_order, created_at) "
            "VALUES (?, 'X', ?, ?, ?, ?, ?, 'Sesi - 1', ?, ?)",
            (session_id, code, name, name, f"{cls} / Sesi - 1", cls, idx, now),
        )
    db_conn.commit()

    # Day 1: PPLG exam (only RPL students 101 & 102 appear; 103 TPM is NOT in file)
    day1 = _make_parsed_file(
        filename="pplg_day1.xls",
        grade="X",
        subject="PPLG",
        rows=[
            ("101", "ANDI RPL", "X RPL", "TU", None),
            ("102", "CITRA RPL", "X RPL", "SCORED", Decimal("75")),
        ],
        exported_at="2026-12-07T10:00:00",
    )
    res1 = commit_merge(db_conn, session_id, [day1])
    assert res1.total_new_tu == 1
    assert res1.total_new_scored == 1

    # Verify 103 (TPM) has NO score row at all (genuinely empty, NOT TU!)
    stu103_id = db_conn.execute(
        "SELECT id FROM students WHERE session_id = ? AND participant_code = '103'", (session_id,)
    ).fetchone()["id"]
    assert db_conn.execute("SELECT COUNT(*) FROM scores WHERE student_id = ?", (stu103_id,)).fetchone()[0] == 0

    # Day 2 (Susulan): 101 takes exam and gets 88; 102 is blank in susulan file;
    # plus an incoming row with unknown code '999' & duplicate name 'BUDI SANTOSO' -> MUST be ambiguous!
    day2 = _make_parsed_file(
        filename="pplg_susulan.xls",
        grade="X",
        subject="PPLG",
        rows=[
            ("101", "ANDI RPL", "X RPL", "SCORED", Decimal("88")),
            ("102", "CITRA RPL", "X RPL", "TU", None),
            ("999", "BUDI SANTOSO", "X RPL", "SCORED", Decimal("80")),
        ],
        exported_at="2026-12-08T10:00:00",
    )
    res2 = commit_merge(db_conn, session_id, [day2])
    assert res2.total_updated_followup == 1
    assert res2.total_preserved == 1
    assert res2.total_ambiguous == 1
    assert res2.total_unmatched == 1

    # Check DB values: 101 -> 88, 102 -> still 75, 103 -> still absent, 104 & 105 -> untouched!
    rows = {
        r["participant_code"]: (r["status"], r["score_real"])
        for r in db_conn.execute(
            """
            SELECT st.participant_code, sc.status, sc.score_real
            FROM scores sc JOIN students st ON st.id = sc.student_id
            WHERE sc.session_id = ?
            """,
            (session_id,),
        ).fetchall()
    }
    assert rows == {"101": ("SCORED", "88"), "102": ("SCORED", "75")}

    # Protect MANUAL edits by default; overwrite only when overwrite_manual=True
    db_conn.execute(
        """
        UPDATE scores SET score_real = '91', source_type = 'MANUAL'
        WHERE student_id = (SELECT id FROM students WHERE session_id = ? AND participant_code = '101')
        """,
        (session_id,),
    )
    db_conn.commit()

    day3 = _make_parsed_file(
        filename="pplg_reupload.xls",
        grade="X",
        subject="PPLG",
        rows=[("101", "ANDI RPL", "X RPL", "SCORED", Decimal("70"))],
        exported_at="2026-12-09T10:00:00",
    )
    res3 = commit_merge(db_conn, session_id, [day3], options=MergeOptions(overwrite_manual=False))
    assert res3.total_preserved_manual == 1
    val_after = db_conn.execute(
        "SELECT score_real, source_type FROM scores "
        "WHERE student_id = (SELECT id FROM students WHERE session_id = ? AND participant_code = '101')",
        (session_id,),
    ).fetchone()
    assert (val_after["score_real"], val_after["source_type"]) == ("91", "MANUAL")

    res4 = commit_merge(db_conn, session_id, [day3], options=MergeOptions(overwrite_manual=True))
    assert res4.total_updated_score == 1
    val_overwritten = db_conn.execute(
        "SELECT score_real, source_type FROM scores "
        "WHERE student_id = (SELECT id FROM students WHERE session_id = ? AND participant_code = '101')",
        (session_id,),
    ).fetchone()
    assert (val_overwritten["score_real"], val_overwritten["source_type"]) == ("70", "CBT_XLS")
