from decimal import Decimal

from app.services.xls_parser import ParsedCbtFile, ParsedCbtStudentRow, split_parsed_by_grade


def _row(n, grade, score):
    return ParsedCbtStudentRow(
        row_number=n, seq_no=n, participant_code=f"2026{n:04d}", full_name=f"SISWA {n}",
        full_name_norm=f"siswa {n}", class_label_raw=f"{grade} RPL", class_name=f"{grade} RPL",
        exam_shift=None, grade_from_class=grade,
        status="SCORED" if score is not None else "TU",
        score_real=Decimal(str(score)) if score is not None else None,
    )


def _file(rows, title_grade=None):
    return ParsedCbtFile(
        filename="agama.xls", sheet_name="Sheet1", title_raw="Daftar Nilai Ujian Agama",
        detected_grade=title_grade, title_grade=title_grade, class_majority_grade="X",
        detected_subject="Agama", detected_subject_key="agama", cbt_exported_at=None,
        cbt_exported_raw=None, rows=rows, total_rows=len(rows),
        warnings=["Kolom Kelas memuat lebih dari satu tingkat kelas (X: 2)"],
    )


def test_mixed_grade_file_is_split_per_grade():
    rows = [_row(1, "X", 80), _row(2, "X", 0), _row(3, "XI", 70.5), _row(4, "XII", None), _row(5, "XII", 90)]
    parts = split_parsed_by_grade(_file(rows))
    assert [p.detected_grade for p in parts] == ["X", "XI", "XII"]
    assert [p.total_rows for p in parts] == [2, 1, 2]
    assert parts[0].zero_score_count == 1 and parts[1].decimal_score_count == 1
    assert parts[2].tu_count == 1 and parts[2].scored_count == 1
    assert all("[KELAS" in p.filename for p in parts)
    assert not any(w.startswith("Kolom Kelas memuat") for p in parts for w in p.warnings)


def test_single_grade_file_is_untouched():
    parsed = _file([_row(1, "XI", 80), _row(2, "XI", None)], title_grade="XI")
    assert split_parsed_by_grade(parsed) == [parsed]
