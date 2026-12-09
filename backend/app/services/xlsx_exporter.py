"""Pure `openpyxl` Excel `.xlsx` exporter matching the school Master workbook layout."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Literal

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.services.conversion import (
    ScoreInput,
    convert_subject_scores,
    list_conversion_rules,
    resolve_effective_rule,
)
from app.services.normalization import VALID_GRADES

ExportMode = Literal["CONVERTED", "REAL", "BOTH"]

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
    score_matrix: dict[tuple[int, int], tuple[int | float | str | None, str | None, bool]],
    highlight_tu: bool,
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
    ws.freeze_panes = "E3" if subj_count > 0 else "C3"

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


def _build_score_matrix(
    conn: sqlite3.Connection,
    session_id: int,
    grade_level: str,
    subjects: list[sqlite3.Row],
    *,
    mode: Literal["CONVERTED", "REAL"],
    rules_cache: list,
) -> dict[tuple[int, int], tuple[int | float | str | None, str | None, bool]]:
    """Build `(student_id, subject_id) -> (excel_value, number_format, is_tu)` for one sheet."""
    matrix: dict[tuple[int, int], tuple[int | float | str | None, str | None, bool]] = {}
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


def export_session_xlsx(
    conn: sqlite3.Connection,
    session_id: int,
    *,
    export_mode: ExportMode = "CONVERTED",
    grades: list[str] | None = None,
    highlight_tu: bool = True,
    output_path: Path | str | None = None,
) -> ExportResult:
    """Export a session to a formatted `.xlsx` workbook (bytes and/or saved to disk)."""
    if export_mode not in ("CONVERTED", "REAL", "BOTH"):
        raise ValueError(f"export_mode tidak valid: {export_mode!r}")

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

    rules_cache = list_conversion_rules(conn, session_id)

    # Preload students & subjects per grade
    grade_data: dict[str, tuple[list[sqlite3.Row], list[sqlite3.Row]]] = {}
    for g in selected_grades:
        students = conn.execute(
            """
            SELECT id, participant_code, full_name, class_label_raw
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

    # Plan sheets to generate
    sheet_plan: list[tuple[str, str, Literal["CONVERTED", "REAL"]]] = []
    if export_mode == "CONVERTED":
        for g in selected_grades:
            sheet_plan.append((f"KELAS {g}", g, "CONVERTED"))
    elif export_mode == "REAL":
        for g in selected_grades:
            sheet_plan.append((f"KELAS {g}", g, "REAL"))
    else:  # BOTH -> 6 sheets: KELAS X, XI, XII then KELAS X (REAL), XI (REAL), XII (REAL)
        for g in selected_grades:
            sheet_plan.append((f"KELAS {g}", g, "CONVERTED"))
        for g in selected_grades:
            sheet_plan.append((f"KELAS {g} (REAL)", g, "REAL"))

    wb = openpyxl.Workbook()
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
        _write_grade_sheet(
            ws,
            students=students,
            subjects=subjects,
            score_matrix=matrix,
            highlight_tu=highlight_tu,
        )
        sheet_names.append(sheet_title)

    buf = BytesIO()
    wb.save(buf)
    wb.close()
    content = buf.getvalue()

    suffix = {"CONVERTED": "", "REAL": " (REAL)", "BOTH": " (KONVERSI & REAL)"}[export_mode]
    clean_session_name = _sanitize_filename(str(sess["name"]))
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
