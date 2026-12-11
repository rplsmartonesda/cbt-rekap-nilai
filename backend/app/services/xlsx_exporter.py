"""Pure `openpyxl` Excel `.xlsx` exporter matching the school Master workbook layout."""

from __future__ import annotations

import re
import sqlite3
from copy import copy
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Literal

import openpyxl
from openpyxl.cell import Cell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.views import Selection

from app.services.attendance import list_tu_subjects, load_attendance_preview, school_subject_key
from app.services.conversion import (
    ScoreInput,
    convert_subject_scores,
    list_conversion_rules,
    resolve_effective_rule,
)
from app.services.normalization import VALID_GRADES, normalize_subject_key
from app.services.preferences_service import hex_to_openpyxl_rgb
from app.services.recap_styles import apply_excel_style, effective_style, load_grade_styles

ExportMode = Literal["CONVERTED", "REAL", "BOTH", "TU_ONLY"]
ScoreCell = tuple[int | float | str | None, str | None, bool]

# Styling palette (clean Calibri 11, navy header accent, subtle print-friendly fills)
_FONT_DATA = Font(name="Calibri", size=11, bold=False, color="0B1B33")
_FONT_HEADER = Font(name="Calibri", size=11, bold=True, color="0B1B33")
_FONT_TU = Font(name="Calibri", size=11, bold=True, color="9F1239")

_FILL_HEADER = PatternFill(fill_type="solid", start_color="E6EDF5", end_color="E6EDF5")
_FILL_SUBHEADER = PatternFill(fill_type="solid", start_color="F0F5FA", end_color="F0F5FA")
_FILL_TU = PatternFill(fill_type="solid", start_color="FFF1F2", end_color="FFF1F2")

_THIN_SIDE = Side(style="thin", color="CBD5E1")
_HEADER_BOTTOM_SIDE = Side(style="medium", color="0B1B33")
_BORDER_DATA = Border(left=_THIN_SIDE, right=_THIN_SIDE, top=_THIN_SIDE, bottom=_THIN_SIDE)
_BORDER_HEADER = Border(
    left=_THIN_SIDE, right=_THIN_SIDE, top=_THIN_SIDE, bottom=_HEADER_BOTTOM_SIDE
)

_ALIGN_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
_ALIGN_LEFT = Alignment(horizontal="left", vertical="center")
_ALIGN_RIGHT = Alignment(horizontal="right", vertical="center")


def _set_export_freeze_panes(ws: openpyxl.worksheet.worksheet.Worksheet, has_subjects: bool) -> None:
    """Freeze identity columns and headers with valid active cells in every pane."""
    first_scroll_col = "E" if has_subjects else "C"
    ws.freeze_panes = f"{first_scroll_col}3"
    ws.sheet_view.selection = [
        Selection(pane="topRight", activeCell=f"{first_scroll_col}1", sqref=f"{first_scroll_col}1"),
        Selection(pane="bottomLeft", activeCell="A3", sqref="A3"),
        Selection(pane="bottomRight", activeCell=f"{first_scroll_col}3", sqref=f"{first_scroll_col}3"),
    ]


@dataclass(slots=True)
class ExportResult:
    filename: str
    content: bytes
    sheet_names: list[str]
    saved_path: str | None = None


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", name).strip().strip(".")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or "REKAP_NILAI_CBT"


def _decimal_to_excel_number(value: Decimal, decimal_places: int | None = None) -> tuple[int | float, str]:
    """Convert Decimal to native Excel numeric type (int/float) + Excel number_format."""
    if value == value.to_integral_value() and (decimal_places is None or decimal_places == 0):
        return int(value), "0"
    num = float(str(value))
    if decimal_places is not None and decimal_places > 0:
        return num, "0." + ("0" * decimal_places)
    # Real score with decimals (e.g. 72.5)
    return num, "0.##"


def _write_grade_sheet(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    *,
    students: list[sqlite3.Row],
    subjects: list[sqlite3.Row],
    score_matrix: dict[tuple[int, int], ScoreCell],
    highlight_tu: bool,
    empty_cell_fill: PatternFill | None = None,
) -> None:
    """Populate one worksheet following the exact Master `.xlsx` structure."""
    subj_count = len(subjects)

    # Row 1 & 2 merged identity headers: A1:A2 .. D1:D2
    identity_headers = ["No", "Kode Peserta", "Nama Lengkap", "Kelas"]
    for col_idx, label in enumerate(identity_headers, start=1):
        col_letter = get_column_letter(col_idx)
        ws.merge_cells(f"{col_letter}1:{col_letter}2")
        top_cell = ws.cell(row=1, column=col_idx, value=label)
        top_cell.font = _FONT_HEADER
        top_cell.fill = _FILL_HEADER
        top_cell.alignment = _ALIGN_CENTER
        top_cell.border = _BORDER_DATA
        bot_cell = ws.cell(row=2, column=col_idx)
        bot_cell.fill = _FILL_HEADER
        bot_cell.border = _BORDER_HEADER

    # Subject header block (ONLY if subj_count > 0; never create invalid E1:D1 merge!)
    if subj_count > 0:
        last_col_idx = 4 + subj_count
        if subj_count > 1:
            ws.merge_cells(start_row=1, start_column=5, end_row=1, end_column=last_col_idx)
        nilai_cell = ws.cell(row=1, column=5, value="Nilai")
        nilai_cell.font = _FONT_HEADER
        nilai_cell.fill = _FILL_HEADER
        nilai_cell.alignment = _ALIGN_CENTER
        for col_idx in range(5, last_col_idx + 1):
            c1 = ws.cell(row=1, column=col_idx)
            c1.fill = _FILL_HEADER
            c1.border = _BORDER_DATA

        for offset, subj in enumerate(subjects):
            col_idx = 5 + offset
            c2 = ws.cell(row=2, column=col_idx, value=str(subj["display_name"]))
            c2.font = _FONT_HEADER
            c2.fill = _FILL_SUBHEADER
            c2.alignment = _ALIGN_CENTER
            c2.border = _BORDER_HEADER

    ws.row_dimensions[1].height = 22
    ws.row_dimensions[2].height = 30.6

    # Freeze panes safely
    _set_export_freeze_panes(ws, subj_count > 0)

    # Track column widths
    max_code_len = len("Kode Peserta")
    max_name_len = len("Nama Lengkap")
    max_class_len = len("Kelas")

    # Data rows starting at Row 3
    for seq_no, stu in enumerate(students, start=1):
        row_idx = seq_no + 2
        student_id = int(stu["id"])
        code_str = str(stu["participant_code"])
        name_str = str(stu["full_name"])
        class_str = str(stu["class_label_raw"])

        max_code_len = max(max_code_len, len(code_str))
        max_name_len = max(max_name_len, len(name_str))
        max_class_len = max(max_class_len, len(class_str))

        c_no = ws.cell(row=row_idx, column=1, value=seq_no)
        c_no.font = _FONT_DATA
        c_no.alignment = _ALIGN_CENTER
        c_no.border = _BORDER_DATA
        c_no.number_format = "0"

        c_code = ws.cell(row=row_idx, column=2, value=code_str)
        c_code.font = _FONT_DATA
        c_code.alignment = _ALIGN_CENTER
        c_code.border = _BORDER_DATA
        c_code.number_format = "@"

        c_name = ws.cell(row=row_idx, column=3, value=name_str)
        c_name.font = _FONT_DATA
        c_name.alignment = _ALIGN_LEFT
        c_name.border = _BORDER_DATA

        c_cls = ws.cell(row=row_idx, column=4, value=class_str)
        c_cls.font = _FONT_DATA
        c_cls.alignment = _ALIGN_LEFT
        c_cls.border = _BORDER_DATA

        for offset, subj in enumerate(subjects):
            col_idx = 5 + offset
            subj_id = int(subj["id"])
            entry = score_matrix.get((student_id, subj_id))
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.border = _BORDER_DATA

            if entry is None or entry[0] is None:
                # Student not enrolled in this subject -> leave cell empty (None)
                cell.value = None
                cell.font = _FONT_DATA
                cell.alignment = _ALIGN_CENTER
                if empty_cell_fill is not None:
                    cell.fill = empty_cell_fill
            else:
                val, num_fmt, is_tu = entry
                cell.value = val
                cell.alignment = _ALIGN_CENTER
                if is_tu:
                    cell.font = _FONT_TU if highlight_tu else _FONT_DATA
                    if highlight_tu:
                        cell.fill = _FILL_TU
                else:
                    cell.font = _FONT_DATA
                    if num_fmt:
                        cell.number_format = num_fmt

        ws.row_dimensions[row_idx].height = 18

    # Column widths with clean padding
    ws.column_dimensions["A"].width = 5.5
    ws.column_dimensions["B"].width = min(max(max_code_len + 3, 13), 22)
    ws.column_dimensions["C"].width = min(max(max_name_len + 4, 24), 42)
    ws.column_dimensions["D"].width = min(max(max_class_len + 3, 18), 32)
    for offset, subj in enumerate(subjects):
        col_letter = get_column_letter(5 + offset)
        header_len = len(str(subj["display_name"]))
        ws.column_dimensions[col_letter].width = min(max(header_len + 2, 10.5), 18)


def _copy_cell_style(source, target) -> None:
    """Copy style components across workbooks (their internal style IDs differ)."""
    target.font = copy(source.font)
    target.fill = copy(source.fill)
    target.border = copy(source.border)
    target.alignment = copy(source.alignment)
    target.protection = copy(source.protection)
    target.number_format = source.number_format


def _reference_column(subject: sqlite3.Row, headers: dict[int, str]) -> int | None:
    names = (subject["display_name"], subject["canonical_key"])
    for name in names:
        exact = [col for col, label in headers.items() if normalize_subject_key(label) == normalize_subject_key(name)]
        if len(exact) == 1:
            return exact[0]
    equivalents = {school_subject_key(name) for name in names}
    matches = [col for col, label in headers.items() if school_subject_key(label) in equivalents]
    return matches[0] if len(matches) == 1 else None


def _copy_width(source, source_col: int, target, dest_col: int) -> bool:
    letter = get_column_letter(source_col)
    dimension = source.column_dimensions.get(letter)
    if dimension is None:
        dimension = next(
            (dim for dim in source.column_dimensions.values() if (dim.min or 0) <= source_col <= (dim.max or 0)),
            None,
        )
    if dimension is None:
        return False
    result = target.column_dimensions[get_column_letter(dest_col)]
    result.width = dimension.width
    result.hidden = dimension.hidden
    result.bestFit = dimension.bestFit
    return True


def _write_student_identity(ws, row: int, seq_no: int, student: sqlite3.Row, template, donor_row: int) -> None:
    code = str(student["participant_code"])
    excel_code = int(code) if code.isascii() and code.isdecimal() and (code == "0" or not code.startswith("0")) else code
    values = (seq_no, excel_code, str(student["full_name"]), str(student["class_label_raw"]))
    for col, value in enumerate(values, start=1):
        cell = ws.cell(row, col, value)
        if isinstance(value, str):
            cell.data_type = "s"
        _copy_cell_style(template.cell(donor_row, col), cell)


def _write_school_style_sheet(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    template: openpyxl.worksheet.worksheet.Worksheet,
    *,
    students: list[sqlite3.Row],
    subjects: list[sqlite3.Row],
    score_matrix: dict[tuple[int, int], ScoreCell],
    highlight_tu: bool,
    empty_cell_fill: PatternFill | None,
) -> None:
    """Use the data-free latest school workbook as the exact formatting reference."""
    count = len(subjects)
    headers = {cell.column: cell.value for cell in template[2][4:] if isinstance(cell.value, str)}
    subject_columns = [_reference_column(subject, headers) for subject in subjects]
    fallback_col = next((col for col in headers if col > 5), 5)
    source_data_last_row = template.max_row - 2
    score_donor_row = template.max_row - 1
    blank_donor_row = template.max_row

    for col in range(1, 5 + count):
        source_col = col if col <= 4 else subject_columns[col - 5]
        for row in (1, 2):
            donor_col = col if row == 1 else source_col or fallback_col
            donor = template.cell(row, min(donor_col, template.max_column))
            cell = ws.cell(row, col)
            if donor.has_style:
                _copy_cell_style(donor, cell)
            if col <= 4:
                cell.value = template.cell(row, col).value
            elif row == 1 and col == 5:
                cell.value = "Nilai"
            elif row == 2 and col <= 4 + count:
                display_name = str(subjects[col - 5]["display_name"])
                reference_header = headers.get(source_col)
                cell.value = (
                    reference_header
                    if isinstance(reference_header, str) and reference_header.strip() == display_name
                    else display_name
                )
                cell.data_type = "s"
                if source_col is None:
                    alignment = copy(cell.alignment)
                    alignment.horizontal = "center"
                    alignment.vertical = "center"
                    alignment.wrap_text = True
                    cell.alignment = alignment
        if source_col is None or not _copy_width(template, source_col, ws, col):
            if 5 <= col <= 4 + count:
                ws.column_dimensions[get_column_letter(col)].width = min(max(len(subjects[col - 5]["display_name"]) + 2, 10), 20)

    for col in range(1, 5):
        ws.merge_cells(start_row=1, start_column=col, end_row=2, end_column=col)
    if count > 1:
        ws.merge_cells(start_row=1, start_column=5, end_row=1, end_column=4 + count)
    ws.row_dimensions[1].height = template.row_dimensions[1].height
    ws.row_dimensions[2].height = template.row_dimensions[2].height
    ws.sheet_format.defaultRowHeight = template.sheet_format.defaultRowHeight
    _set_export_freeze_panes(ws, count > 0)

    base_score = template.cell(score_donor_row, 5)
    base_blank = template.cell(blank_donor_row, 5)
    donors = []
    for source_col in subject_columns:
        donor_col = source_col or fallback_col
        scored = template.cell(score_donor_row, donor_col)
        blank = template.cell(blank_donor_row, donor_col)
        donors.append((
            scored if scored.has_style and scored.fill.patternType != "solid" else base_score,
            blank if blank.fill.patternType == "solid" else base_blank,
        ))

    for seq_no, stu in enumerate(students, start=1):
        row = seq_no + 2
        sid = int(stu["id"])
        donor_row = row if row <= source_data_last_row else 3
        _write_student_identity(ws, row, seq_no, stu, template, donor_row)

        for col, (subject, (scored, blank)) in enumerate(zip(subjects, donors), start=5):
            entry = score_matrix.get((sid, int(subject["id"])))
            cell = ws.cell(row, col)
            _copy_cell_style(scored, cell)
            cell.border = copy(base_score.border)
            alignment = copy(scored.alignment)
            alignment.horizontal = "center"
            cell.alignment = alignment
            if entry is None or entry[0] is None:
                cell.fill = copy(empty_cell_fill or blank.fill)
                continue
            value, number_format, is_tu = entry
            cell.value = value
            if is_tu and highlight_tu:
                font = copy(cell.font)
                font.color = _FONT_TU.color
                font.bold = True
                cell.font = font
                cell.fill = copy(_FILL_TU)
            elif number_format:
                cell.number_format = number_format
        ws.row_dimensions[row].height = template.row_dimensions[donor_row].height


def _build_score_matrix(
    conn: sqlite3.Connection,
    session_id: int,
    grade_level: str,
    subjects: list[sqlite3.Row],
    *,
    mode: Literal["CONVERTED", "REAL"],
    rules_cache: list,
) -> dict[tuple[int, int], ScoreCell]:
    """Build `(student_id, subject_id) -> (value, format, TU)`."""
    matrix: dict[tuple[int, int], ScoreCell] = {}
    if not subjects:
        return matrix

    # Load all scores for this grade's subjects in one query
    subj_ids = [int(s["id"]) for s in subjects]
    placeholders = ",".join("?" for _ in subj_ids)
    rows = conn.execute(
        f"""
        SELECT student_id, subject_id, status, score_real, source_type
        FROM scores
        WHERE session_id = ? AND subject_id IN ({placeholders})
        """,
        [session_id, *subj_ids],
    ).fetchall()

    by_subject: dict[int, list[ScoreInput]] = {sid: [] for sid in subj_ids}
    for r in rows:
        sid = int(r["subject_id"])
        by_subject[sid].append(
            ScoreInput(
                student_id=int(r["student_id"]),
                status=r["status"],
                score_real=Decimal(r["score_real"]) if r["score_real"] is not None else None,
                source_type=r["source_type"],
            )
        )

    for subj in subjects:
        subj_id = int(subj["id"])
        entries = by_subject.get(subj_id, [])

        if mode == "REAL":
            for e in entries:
                if e.status == "TU" or e.score_real is None:
                    matrix[(e.student_id, subj_id)] = ("TU", None, True)
                else:
                    num, fmt = _decimal_to_excel_number(e.score_real, decimal_places=None)
                    matrix[(e.student_id, subj_id)] = (num, fmt, False)
        else:
            rule = resolve_effective_rule(
                conn, session_id, grade_level, subj_id, rules_cache=rules_cache
            )
            conv_result = convert_subject_scores(entries, rule)
            for student_id, conv in conv_result.scores_by_student.items():
                if conv.is_tu or conv.numeric_value is None:
                    matrix[(student_id, subj_id)] = ("TU", None, True)
                else:
                    dp = None if conv.is_bypassed else rule.decimal_places
                    num, fmt = _decimal_to_excel_number(conv.numeric_value, decimal_places=dp)
                    matrix[(student_id, subj_id)] = (num, fmt, False)

    return matrix


def _append_report_row(ws, values) -> None:
    cells = [Cell(ws, value=value) for value in values]
    for cell in cells:
        if isinstance(cell.value, str):
            cell.data_type = "s"
        cell.font = _FONT_DATA
        cell.alignment = _ALIGN_LEFT
    ws.append(cells)


def _format_report(ws, widths: tuple[int, ...], *, header_row: int = 1) -> None:
    for col, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for cell in ws[header_row]:
        cell.font = _FONT_HEADER
        cell.fill = _FILL_HEADER
    ws.row_dimensions[header_row].height = 22
    ws.freeze_panes = f"A{header_row + 1}"
    ws.auto_filter.ref = f"A{header_row}:{get_column_letter(len(widths))}{ws.max_row}"


def _write_tu_summary(wb, conn: sqlite3.Connection, session_id: int, grade_data: dict) -> str:
    ws = wb.create_sheet("Rekap TU")
    _append_report_row(ws, ["Tingkat", "Kelas", "Kode Peserta", "Nama Siswa", "Total TU", "Rincian TU"])
    for grade, (students, _) in grade_data.items():
        tu_subjects = list_tu_subjects(conn, session_id, grade)
        for student in students:
            subjects = tu_subjects.get(student["id"], [])
            _append_report_row(ws, [
                grade, student["class_name"], student["participant_code"], student["full_name"],
                len(subjects), ", ".join(subjects),
            ])
    _format_report(ws, (12, 18, 18, 39, 13, 78))
    return ws.title


def _write_attendance_comparison(wb, preview: dict, selected_grades: list[str]) -> str:
    ws = wb.create_sheet("Sinkronisasi TU")
    _append_report_row(ws, ["File ketidakhadiran", preview["filename"]])
    ws.merge_cells("B1:K1")
    _append_report_row(ws, [
        "Tingkat", "Kelas", "Kode Peserta", "Nama Siswa", "Tanggal di File", "Mapel di File / CBT",
        "Status CBT", "Tanda di File", "Hasil", "Keterangan", "Catatan di File", "Sheet Sumber",
    ])
    for row in preview["rows"]:
        if row["grade"] not in selected_grades:
            continue
        _append_report_row(ws, [
            row["grade"], row["class_name"], row["code"], row["name"], row["date"], row["subject"],
            {"TU": "TU", "SCORED": "Ada nilai"}.get(row["cbt_status"], ""), row["mark"], row["status_label"],
            row["reason"], row["note"], row["sheet"],
        ])
    _format_report(ws, (12, 18, 18, 38, 18, 36, 16, 14, 22, 76, 45, 15), header_row=2)
    return ws.title


def _write_tu_only_grade(ws, template, students, subjects, matrix) -> None:
    """Build the separate TU workbook using the school's report layout."""
    report_total_col = template.max_column
    headers = {cell.column: cell.value for cell in template[2][4:report_total_col - 1] if isinstance(cell.value, str)}
    subject_donor_col = next(iter(headers))
    subject_ids_with_tu = {subject_id for (_, subject_id), entry in matrix.items() if entry[2]}
    student_ids_with_tu = {student_id for (student_id, _), entry in matrix.items() if entry[2]}
    subject_slots = {}
    extra_columns = []
    for subject in subjects:
        reference_col = _reference_column(subject, {col: label for col, label in headers.items() if col not in subject_slots})
        if reference_col is not None:
            subject_slots[reference_col] = subject["id"]
        elif subject["id"] in subject_ids_with_tu:
            extra_columns.append((subject_donor_col, subject["display_name"], subject["id"]))

    subject_columns = [(col, label, subject_slots.get(col)) for col, label in headers.items()] + extra_columns
    total_col = len(subject_columns) + 5
    last_subject_letter = get_column_letter(total_col - 1)
    source_columns = [1, 2, 3, 4, *(ref_col for ref_col, _, _ in subject_columns), report_total_col]
    for col, source_col in enumerate(source_columns, start=1):
        for row in (1, 2):
            donor = template.cell(row, source_col)
            target = ws.cell(row, col)
            _copy_cell_style(donor, target)
            if col <= 4 or col == total_col or (row == 1 and col == 5):
                target.value = donor.value
        if 5 <= col < total_col:
            label = subject_columns[col - 5][1]
            header = ws.cell(2, col, label)
            header.data_type = "s"
        _copy_width(template, source_col, ws, col)

    for added_col, (_, label, _) in enumerate(extra_columns, start=total_col - len(extra_columns)):
        ws.column_dimensions[get_column_letter(added_col)].width = min(max(len(label) + 2, 10), 20)
    for merged in template.merged_cells.ranges:
        if merged.min_col == 5:
            ws.merge_cells(f"E1:{last_subject_letter}1")
        elif merged.min_col == report_total_col:
            ws.merge_cells(start_row=1, start_column=total_col, end_row=2, end_column=total_col)
        else:
            ws.merge_cells(str(merged))
    ws.sheet_format = copy(template.sheet_format)
    ws.sheet_view.zoomScale = template.sheet_view.zoomScale
    ws.sheet_view.zoomScaleNormal = template.sheet_view.zoomScaleNormal
    ws.sheet_view.showGridLines = template.sheet_view.showGridLines
    for row in (1, 2):
        ws.row_dimensions[row].height = template.row_dimensions[row].height

    participants = [student for student in students if student["id"] in student_ids_with_tu]
    for seq_no, student in enumerate(participants, start=1):
        row = seq_no + 2
        _write_student_identity(ws, row, seq_no, student, template, 3)
        ws.row_dimensions[row].height = template.row_dimensions[3].height
        for col, (source_col, _, subject_id) in enumerate(subject_columns, start=5):
            entry = matrix.get((student["id"], subject_id))
            is_tu = entry is not None and entry[2]
            donor_row = 5 if is_tu else 4 if entry is None else 3
            cell = ws.cell(row, col, 1 if is_tu else None)
            _copy_cell_style(template.cell(donor_row, source_col), cell)
        total_cell = ws.cell(row, total_col, f"=SUM(E{row}:{last_subject_letter}{row})")
        _copy_cell_style(template.cell(3, report_total_col), total_cell)

    footer_row = len(participants) + 3
    ws.row_dimensions[footer_row].height = template.row_dimensions[6].height
    for col, (source_col, _, _) in enumerate(subject_columns, start=5):
        letter = get_column_letter(col)
        total = f"=SUM({letter}3:{letter}{footer_row - 1})" if participants else 0
        _copy_cell_style(template.cell(6, source_col), ws.cell(footer_row, col, total))


def export_session_xlsx(
    conn: sqlite3.Connection,
    session_id: int,
    *,
    export_mode: ExportMode = "CONVERTED",
    grades: list[str] | None = None,
    highlight_tu: bool = True,
    empty_cell_color: str | None = None,
    output_path: Path | str | None = None,
) -> ExportResult:
    """Export a session to a formatted `.xlsx` workbook (bytes and/or saved to disk)."""
    if export_mode not in ("CONVERTED", "REAL", "BOTH", "TU_ONLY"):
        raise ValueError(f"export_mode tidak valid: {export_mode!r}")
    tu_only = export_mode == "TU_ONLY"

    sess = conn.execute(
        "SELECT id, name FROM exam_sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    if sess is None:
        raise ValueError(f"Sesi ujian #{session_id} tidak ditemukan.")

    if grades is None:
        selected_grades = list(VALID_GRADES)
    else:
        normalized_req = {g.upper() for g in grades}
        invalid = normalized_req - set(VALID_GRADES)
        if invalid:
            raise ValueError(f"Tingkat kelas tidak valid: {sorted(invalid)}")
        selected_grades = [g for g in VALID_GRADES if g in normalized_req]
        if not selected_grades:
            raise ValueError("Pilih minimal 1 tingkat kelas untuk di-export.")

    rules_cache = [] if tu_only else list_conversion_rules(conn, session_id)

    # Preload students & subjects per grade
    grade_data: dict[str, tuple[list[sqlite3.Row], list[sqlite3.Row]]] = {}
    grade_styles: dict[str, dict[str, dict]] = {}
    for g in selected_grades:
        students = conn.execute(
            """
            SELECT id, participant_code, full_name, class_label_raw, class_name
            FROM students
            WHERE session_id = ? AND grade_level = ?
            ORDER BY sort_order, id
            """,
            (session_id, g),
        ).fetchall()
        subjects = conn.execute(
            """
            SELECT id, canonical_key, display_name
            FROM subjects
            WHERE session_id = ? AND grade_level = ?
            ORDER BY sort_order, id
            """,
            (session_id, g),
        ).fetchall()
        grade_data[g] = (students, subjects)
        if not tu_only:
            grade_styles[g] = load_grade_styles(conn, session_id, g)

    # Plan sheets to generate
    sheet_plan: list[tuple[str, str, Literal["CONVERTED", "REAL"]]] = []
    if export_mode == "CONVERTED":
        for g in selected_grades:
            sheet_plan.append((f"KELAS {g}", g, "CONVERTED"))
    elif export_mode in ("REAL", "TU_ONLY"):
        for g in selected_grades:
            sheet_plan.append((f"KELAS {g}", g, "REAL"))
    else:  # BOTH -> 6 sheets: KELAS X, XI, XII then KELAS X (REAL), XI (REAL), XII (REAL)
        for g in selected_grades:
            sheet_plan.append((f"KELAS {g}", g, "CONVERTED"))
        for g in selected_grades:
            sheet_plan.append((f"KELAS {g} (REAL)", g, "REAL"))

    empty_cell_fill: PatternFill | None = None
    if empty_cell_color:
        rgb_hex = hex_to_openpyxl_rgb(empty_cell_color)
        empty_cell_fill = PatternFill(
            fill_type="solid",
            start_color=rgb_hex,
            end_color=rgb_hex,
        )

    asset_name = "tu_report_style.xlsx" if tu_only else "school_master_style.xlsx"
    template_path = Path(__file__).resolve().parents[1] / "assets" / asset_name
    template_wb = openpyxl.load_workbook(template_path) if tu_only or template_path.is_file() else None
    wb = openpyxl.Workbook()
    if template_wb is not None:
        wb.loaded_theme = template_wb.loaded_theme
    # Remove default sheet once we populate our planned sheets
    default_ws = wb.active

    sheet_names: list[str] = []
    for idx, (sheet_title, grade, sheet_mode) in enumerate(sheet_plan):
        ws = default_ws if idx == 0 else wb.create_sheet(title=sheet_title)
        ws.title = sheet_title
        students, subjects = grade_data[grade]
        matrix = _build_score_matrix(
            conn,
            session_id,
            grade,
            subjects,
            mode=sheet_mode,
            rules_cache=rules_cache,
        )
        sheet_names.append(sheet_title)
        if tu_only:
            _write_tu_only_grade(ws, template_wb[f"KELAS {grade}"], students, subjects, matrix)
            continue
        if template_wb is not None and f"KELAS {grade}" in template_wb:
            _write_school_style_sheet(
                ws, template_wb[f"KELAS {grade}"], students=students,
                subjects=subjects, score_matrix=matrix,
                highlight_tu=highlight_tu, empty_cell_fill=empty_cell_fill,
            )
        else:
            _write_grade_sheet(
                ws, students=students, subjects=subjects, score_matrix=matrix,
                highlight_tu=highlight_tu, empty_cell_fill=empty_cell_fill,
            )
        styles = grade_styles[grade]
        for offset, subject in enumerate(subjects, start=5):
            apply_excel_style(ws.cell(2, offset), effective_style(styles, None, int(subject["id"])))
        for row_index, student in enumerate(students, start=3):
            student_id = int(student["id"])
            row_style = effective_style(styles, student_id, None)
            for column in range(1, 5):
                apply_excel_style(ws.cell(row_index, column), row_style)
            for column, subject in enumerate(subjects, start=5):
                apply_excel_style(
                    ws.cell(row_index, column),
                    effective_style(styles, student_id, int(subject["id"])),
                )
    if not tu_only:
        sheet_names.append(_write_tu_summary(wb, conn, session_id, grade_data))
        attendance = load_attendance_preview(conn, session_id)
        if attendance is not None:
            sheet_names.append(_write_attendance_comparison(wb, attendance, selected_grades))

    buf = BytesIO()
    wb.save(buf)
    wb.close()
    if template_wb is not None:
        template_wb.close()
    content = buf.getvalue()

    clean_session_name = _sanitize_filename(str(sess["name"]))
    if tu_only:
        session_label = re.sub(r"^(?:DAFTAR|REKAP)\s+NILAI(?:\s+TU)?\s+", "", clean_session_name, flags=re.IGNORECASE)
        filename = f"REKAP NILAI TU {session_label}.xlsx"
    else:
        suffix = {"CONVERTED": "", "REAL": " (REAL)", "BOTH": " (KONVERSI & REAL)"}[export_mode]
        prefix = "" if clean_session_name.upper().startswith("DAFTAR NILAI") else "DAFTAR NILAI "
        filename = f"{prefix}{clean_session_name}{suffix}.xlsx"

    saved_path_str: str | None = None
    if output_path is not None:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        saved_path_str = str(target)

    return ExportResult(
        filename=filename,
        content=content,
        sheet_names=sheet_names,
        saved_path=saved_path_str,
    )
