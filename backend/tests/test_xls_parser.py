"""Tests for CBT `.xls` parser and shared normalization helpers."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from app.services.normalization import (
    extract_grade_and_subject_from_title,
    extract_grade_from_class,
    normalize_participant_code,
    parse_class_label,
    resolve_subject_canonical_key,
)
from app.services.xls_parser import parse_cbt_xls


def test_grade_regex_checks_xii_before_xi_before_x() -> None:
    assert extract_grade_and_subject_from_title("Daftar Nilai Ujian B. Indonesia XII") == (
        "XII",
        "B. Indonesia",
    )
    assert extract_grade_and_subject_from_title("Daftar Nilai Ujian PKK XI") == ("XI", "PKK")
    assert extract_grade_and_subject_from_title("Daftar Nilai Ujian B. Indonesia X") == (
        "X",
        "B. Indonesia",
    )
    assert extract_grade_from_class("XII TPM 5") == "XII"
    assert extract_grade_from_class("XI RPL") == "XI"
    assert extract_grade_from_class("X TEI") == "X"


def test_participant_code_and_class_label_normalization() -> None:
    assert normalize_participant_code(20261424.0) == "20261424"
    assert normalize_participant_code("20261424.0") == "20261424"
    assert normalize_participant_code(" 2026TU942 ") == "2026TU942"
    assert parse_class_label("XI RPL  / Sesi - 2") == ("XI RPL / Sesi - 2", "XI RPL", "Sesi - 2")


def test_default_subject_alias_resolution() -> None:
    existing = {"INDONESIA", "INGGRIS", "BADER", "PKK"}
    assert resolve_subject_canonical_key("B. Indonesia", existing) == ("INDONESIA", "default_alias")
    assert resolve_subject_canonical_key("PKK", existing) == ("PKK", "exact")
    assert resolve_subject_canonical_key(
        "Mapel Khusus", existing, custom_aliases={"MAPEL KHUSUS": "PKK"}
    ) == ("PKK", "custom_alias")


def test_parse_sample_xls_kelas_x(sample_data_dir: Path) -> None:
    path = sample_data_dir / "Daftar Nilai Ujian B. Indonesia X 07122026 152901.xls"
    parsed = parse_cbt_xls(path)

    assert parsed.detected_grade == "X"
    assert parsed.title_grade == "X"
    assert parsed.class_majority_grade == "X"
    assert parsed.detected_subject == "B. Indonesia"
    assert parsed.detected_subject_key == "B. INDONESIA"
    assert parsed.cbt_exported_at == "2026-12-07T15:29:01"
    assert parsed.total_rows == 554
    assert parsed.scored_count == 501
    assert parsed.tu_count == 53
    assert parsed.zero_score_count == 3
    assert parsed.decimal_score_count > 0
    assert parsed.anomalous_codes == []
    assert parsed.warnings == []

    # Ensure zero float '.0' suffix remains on any participant code
    assert all("." not in r.participant_code for r in parsed.rows)

    by_code = {r.participant_code: r for r in parsed.rows}
    # First row: decimal .5 preserved exactly
    assert by_code["20261424"].full_name == "ACHMAD NURCAHYO SUSANTO"
    assert by_code["20261424"].status == "SCORED"
    assert by_code["20261424"].score_real == Decimal("72.5")

    # Blank score row -> TU
    assert by_code["20261428"].status == "TU"
    assert by_code["20261428"].score_real is None

    # Zero score rows -> preserved as real Decimal("0") (not forced to TU at parse time)
    for zcode in ("20261176", "20261080", "20261115"):
        assert by_code[zcode].status == "SCORED"
        assert by_code[zcode].score_real == Decimal("0")


def test_parse_sample_xls_kelas_xi(sample_data_dir: Path) -> None:
    path = sample_data_dir / "Daftar Nilai Ujian PKK XI 07122026 153024.xls"
    # Test parsing via raw bytes (FastAPI UploadFile path)
    parsed = parse_cbt_xls(path.read_bytes(), filename=path.name)

    assert parsed.detected_grade == "XI"
    assert parsed.title_grade == "XI"
    assert parsed.class_majority_grade == "XI"
    assert parsed.detected_subject == "PKK"
    assert parsed.cbt_exported_at == "2026-12-07T15:30:23"
    assert parsed.total_rows == 504
    assert parsed.scored_count == 447
    assert parsed.tu_count == 57
    assert parsed.zero_score_count == 0
    assert parsed.warnings == []

    # Double space in 'XI RPL  / Sesi - 2' cleaned properly
    first = parsed.rows[0]
    assert first.participant_code == "20261942"
    assert first.class_name == "XI RPL"
    assert first.exam_shift == "Sesi - 2"
    assert first.class_label_raw == "XI RPL / Sesi - 2"
    assert first.score_real == Decimal("92.5")


def test_parse_sample_xls_kelas_xii(sample_data_dir: Path) -> None:
    path = sample_data_dir / "Daftar Nilai Ujian B. Indonesia XII 07122026 152843.xls"
    parsed = parse_cbt_xls(path)

    assert parsed.detected_grade == "XII"
    assert parsed.title_grade == "XII"
    assert parsed.class_majority_grade == "XII"
    assert parsed.detected_subject == "B. Indonesia"
    assert parsed.cbt_exported_at == "2026-12-07T15:28:43"
    assert parsed.total_rows == 574
    assert parsed.scored_count == 532
    assert parsed.tu_count == 42
    assert parsed.zero_score_count == 0
    assert parsed.warnings == []
    assert parsed.rows[0].participant_code == "20262518"
    assert parsed.rows[0].score_real == Decimal("75.0")


def test_parse_xls_warns_on_title_vs_class_grade_mismatch(monkeypatch) -> None:
    import xlrd
    from app.services import xls_parser

    class _Cell:
        def __init__(self, ctype, value):
            self.ctype = ctype
            self.value = value

    class _FakeSheet:
        name = "Sheet1"

        def __init__(self, grid):
            self._grid = grid
            self.nrows = len(grid)
            self.ncols = max(len(r) for r in grid)

        def cell(self, r, c):
            val = self._grid[r][c] if c < len(self._grid[r]) else None
            if val is None or val == "":
                return _Cell(xlrd.XL_CELL_EMPTY, "")
            if isinstance(val, (int, float)):
                return _Cell(xlrd.XL_CELL_NUMBER, float(val))
            return _Cell(xlrd.XL_CELL_TEXT, str(val))

        def cell_value(self, r, c):
            return self.cell(r, c).value

    class _FakeWorkbook:
        nsheets = 1

        def __init__(self, sheet):
            self._sheet = sheet

        def sheet_by_index(self, idx):
            return self._sheet

    grid = [
        ["Daftar Nilai Ujian Matematika X"],
        ["Computer Based Test (CBT) SMK ANTARTIKA 1 SIDOARJO"],
        [],
        ["No", "Kode Peserta", "Nama Lengkap", "Kelas", "Nilai"],
        [1, 20261901.0, "SISWA UJI", "XI RPL / Sesi - 2", 82.5],
    ]
    monkeypatch.setattr(
        xls_parser.xlrd,
        "open_workbook",
        lambda **kwargs: _FakeWorkbook(_FakeSheet(grid)),
    )

    parsed = parse_cbt_xls(b"fake-bytes", filename="mismatch.xls")
    assert parsed.title_grade == "X"
    assert parsed.class_majority_grade == "XI"
    assert any("Ketidakcocokan tingkat kelas" in w for w in parsed.warnings)

