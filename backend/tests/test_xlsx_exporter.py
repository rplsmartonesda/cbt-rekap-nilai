"""Unit tests for pure-openpyxl Excel `.xlsx` exporter (modes, styling, 0-subject edge case, round-trip)."""

from __future__ import annotations

import sqlite3
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import openpyxl

from app.services.conversion import upsert_conversion_rule, upsert_grade_rules_bulk
from app.services.merge_engine import commit_merge
from app.services.normalization import normalize_name
from app.services.xls_parser import ParsedCbtFile, ParsedCbtStudentRow, parse_cbt_xls
from app.services.xlsx_exporter import export_session_xlsx
from app.services.xlsx_importer import parse_master_xlsx


def _create_session(conn: sqlite3.Connection, name: str = "PAS Ganjil 26/27") -> int:
    now = "2026-12-09T12:00:00+00:00"
    cur = conn.execute(
        "INSERT INTO exam_sessions (name, academic_year, semester, is_active, created_at, updated_at) "
        "VALUES (?, '2026/2027', 'Ganjil', 1, ?, ?)",
        (name, now, now),
    )
    conn.commit()
    return int(cur.lastrowid)


def _make_file(grade: str, subject: str, rows: list[tuple[str, str, str, str, Decimal | None]]) -> ParsedCbtFile:
    parsed_rows = [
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
        for idx, (code, name, cls, status, score) in enumerate(rows, start=1)
    ]
    return ParsedCbtFile(
        filename=f"{subject}_{grade}.xls",
        sheet_name="Sheet1",
        title_raw=f"Daftar Nilai Ujian {subject} {grade}",
        detected_grade=grade,
        title_grade=grade,
        class_majority_grade=grade,
        detected_subject=subject,
        detected_subject_key=subject.upper(),
        cbt_exported_at="2026-12-07T15:00:00",
        cbt_exported_raw="07-12-2026 15:00:00",
        rows=parsed_rows,
        total_rows=len(parsed_rows),
        scored_count=sum(1 for r in parsed_rows if r.status == "SCORED"),
        tu_count=sum(1 for r in parsed_rows if r.status == "TU"),
    )


def test_export_modes_cell_types_merges_and_zero_subject_edge_case(
    db_conn: sqlite3.Connection, tmp_path: Path
) -> None:
    session_id = _create_session(db_conn, "PAS Ganjil 26/27")

    # Grade X: 2 subjects (INDONESIA for both students; PPLG ONLY for RPL student -> TPM student must be empty!)
    # Grade XI: 0 subjects (edge-case protection!)
    # Grade XII: 1 subject
    f_x_indo = _make_file(
        "X",
        "INDONESIA",
        [
            ("20260001", "ANDI RPL", "X RPL", "SCORED", Decimal("72.5")),
            ("20260002", "BUDI TPM", "X TPM 1", "TU", None),
        ],
    )
    f_x_pplg = _make_file(
        "X",
        "PPLG",
        [
            ("20260001", "ANDI RPL", "X RPL", "SCORED", Decimal("90")),
        ],
    )
    f_xii_indo = _make_file(
        "XII",
        "INDONESIA",
        [
            ("20262001", "CITRA XII", "XII RPL", "SCORED", Decimal("82.5")),
        ],
    )
    commit_merge(db_conn, session_id, [f_x_indo, f_x_pplg, f_xii_indo])

    # Shared mode with grade-specific targets must reach converted Excel sheets.
    upsert_grade_rules_bulk(
        db_conn, session_id, mode="LINEAR",
        targets={"X": ("80", "90"), "XI": ("84", "90"), "XII": ("86", "92")},
    )

    # 1. Mode CONVERTED (3 sheets)
    res_conv = export_session_xlsx(db_conn, session_id, export_mode="CONVERTED", highlight_tu=True)
    assert res_conv.sheet_names == ["KELAS X", "KELAS XI", "KELAS XII", "Rekap TU"]

    wb = openpyxl.load_workbook(BytesIO(res_conv.content))
    ws_x = wb["KELAS X"]
    merges_x = {str(rng) for rng in ws_x.merged_cells.ranges}
    assert {"A1:A2", "B1:B2", "C1:C2", "D1:D2", "E1:F1"}.issubset(merges_x)
    assert ws_x.freeze_panes == "E3"
    assert [(s.pane, s.activeCell, s.sqref) for s in ws_x.sheet_view.selection] == [
        ("topRight", "E1", "E1"),
        ("bottomLeft", "A3", "A3"),
        ("bottomRight", "E3", "E3"),
    ]
    assert [ws_x.cell(2, col).value for col in range(5, 7)] == ["INDONESIA", "PPLG"]
    assert ws_x["E1"].value == "Nilai"
    assert ws_x["E2"].value == "INDONESIA"
    assert ws_x["F2"].value == "PPLG"

    # Numeric int cell (NOT string!), TU cell with highlight, non-enrolled cell is None!
    assert ws_x["E3"].value == 90
    assert isinstance(ws_x["E3"].value, int)
    assert ws_x["F3"].value == 90
    assert ws_x["E4"].value == "TU"
    assert ws_x["E4"].fill.start_color.rgb.endswith("FFF1F2")
    assert ws_x["F4"].value is None  # BUDI TPM does not take PPLG -> empty, NOT TU!
    assert wb["KELAS XII"]["E3"].value == 92
    template = openpyxl.load_workbook(
        Path(__file__).resolve().parents[1] / "app" / "assets" / "school_master_style.xlsx"
    )
    assert str(ws_x["A1"].font) == str(template["KELAS X"]["A1"].font)
    assert str(ws_x["A1"].border) == str(template["KELAS X"]["A1"].border)
    assert ws_x.column_dimensions["C"].width == template["KELAS X"].column_dimensions["C"].width
    assert ws_x.row_dimensions[2].height == template["KELAS X"].row_dimensions[2].height
    assert all(
        cell.value is None
        for sheet in template
        for row in sheet.iter_rows(min_row=3)
        for cell in row
    )
    template.close()

    # Edge-case: KELAS XI has 0 subjects -> must NOT have invalid merge, freeze_panes == C3
    ws_xi = wb["KELAS XI"]
    merges_xi = {str(rng) for rng in ws_xi.merged_cells.ranges}
    assert merges_xi == {"A1:A2", "B1:B2", "C1:C2", "D1:D2"}
    assert ws_xi.freeze_panes == "C3"
    assert ws_xi.sheet_view.selection[-1].activeCell == "C3"
    assert ws_xi["E1"].value is None
    wb.close()

    # 2. Mode REAL (3 sheets, float for .5 decimal)
    res_real = export_session_xlsx(db_conn, session_id, export_mode="REAL")
    assert res_real.sheet_names == ["KELAS X", "KELAS XI", "KELAS XII", "Rekap TU"]
    wb_real = openpyxl.load_workbook(BytesIO(res_real.content))
    ws_xr = wb_real["KELAS X"]
    assert ws_xr["E3"].value == 72.5
    assert isinstance(ws_xr["E3"].value, float)
    assert ws_xr["F3"].value == 90
    assert isinstance(ws_xr["F3"].value, int)
    wb_real.close()

    # 3. Mode BOTH (6 sheets) + save to disk path
    out_file = tmp_path / "out" / "rekap_both.xlsx"
    res_both = export_session_xlsx(db_conn, session_id, export_mode="BOTH", output_path=out_file)
    assert res_both.sheet_names == [
        "KELAS X",
        "KELAS XI",
        "KELAS XII",
        "KELAS X (REAL)",
        "KELAS XI (REAL)",
        "KELAS XII (REAL)",
        "Rekap TU",
    ]
    assert out_file.is_file()
    assert out_file.stat().st_size == len(res_both.content)

    wb_both = openpyxl.load_workbook(out_file)
    assert wb_both["KELAS X"]["E3"].value == 90
    assert wb_both["KELAS X (REAL)"]["E3"].value == 72.5
    wb_both.close()


def test_export_round_trip_with_real_sample_data(
    db_conn: sqlite3.Connection, sample_data_dir: Path
) -> None:
    session_id = _create_session(db_conn, "Round Trip Test")
    files = [
        parse_cbt_xls(sample_data_dir / "Daftar Nilai Ujian B. Indonesia X 07122026 152901.xls"),
        parse_cbt_xls(sample_data_dir / "Daftar Nilai Ujian PKK XI 07122026 153024.xls"),
        parse_cbt_xls(sample_data_dir / "Daftar Nilai Ujian B. Indonesia XII 07122026 152843.xls"),
    ]
    commit_merge(db_conn, session_id, files)

    exported = export_session_xlsx(db_conn, session_id, export_mode="CONVERTED")
    reimported = parse_master_xlsx(exported.content, filename=exported.filename)

    assert [s.grade_level for s in reimported.sheets] == ["X", "XI", "XII"]
    assert len(reimported.get_sheet("X").students) == 554
    assert len(reimported.get_sheet("XI").students) == 504
    assert len(reimported.get_sheet("XII").students) == 574
    assert reimported.total_anomalies == 0
    assert reimported.get_sheet("X").tu_cell_count == 53
    assert reimported.get_sheet("XI").tu_cell_count == 57
    assert reimported.get_sheet("XII").tu_cell_count == 42
