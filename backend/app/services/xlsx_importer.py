"""Importer for existing school Master `.xlsx` recap workbooks using `openpyxl`."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Literal

import openpyxl

from app.db.connection import transaction
from app.services.snapshot_service import create_snapshot, session_has_data
from app.services.normalization import (
    decimal_to_clean_str,
    is_anomalous_class_name,
    is_anomalous_participant_code,
    normalize_name,
    normalize_participant_code,
    normalize_subject_key,
    normalize_whitespace,
    parse_class_label,
    parse_decimal_value,
)

ScoreStatus = Literal["SCORED", "TU"]

_SHEET_GRADE_MAP: dict[str, str] = {
    "KELAS X": "X",
    "KELAS XI": "XI",
    "KELAS XII": "XII",
}


@dataclass(slots=True)
class MasterSubjectColumn:
    col_index: int  # 0-based column index
    raw_header: str
    display_name: str
    canonical_key: str
    was_trimmed: bool = False


@dataclass(slots=True)
class MasterCellValue:
    status: ScoreStatus
    score_value: Decimal | None


@dataclass(slots=True)
class MasterStudentRow:
    row_number: int  # 1-based Excel row number
    sort_order: int
    participant_code: str
    full_name: str
    full_name_norm: str
    class_label_raw: str
    class_name: str
    exam_shift: str | None
    scores: dict[str, MasterCellValue] = field(default_factory=dict)  # keyed by subject canonical_key


@dataclass(slots=True)
class MasterAnomaly:
    sheet_name: str
    grade_level: str
    row_number: int
    kind: Literal["ANOMALOUS_PARTICIPANT_CODE", "ANOMALOUS_CLASS_NAME", "DUPLICATE_PARTICIPANT_CODE"]
    value: str
    student_name: str
    message: str


@dataclass(slots=True)
class ParsedMasterSheet:
    sheet_name: str
    grade_level: str
    subjects: list[MasterSubjectColumn] = field(default_factory=list)
    students: list[MasterStudentRow] = field(default_factory=list)
    anomalies: list[MasterAnomaly] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    trimmed_headers: list[tuple[str, str]] = field(default_factory=list)
    whitespace_score_cells: int = 0
    tu_cell_count: int = 0
    scored_cell_count: int = 0


@dataclass(slots=True)
class ParsedMasterWorkbook:
    filename: str
    sheets: list[ParsedMasterSheet] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def total_students(self) -> int:
        return sum(len(s.students) for s in self.sheets)

    @property
    def total_anomalies(self) -> int:
        return sum(len(s.anomalies) for s in self.sheets)

    def get_sheet(self, grade_level: str) -> ParsedMasterSheet | None:
        for s in self.sheets:
            if s.grade_level == grade_level:
                return s
        return None


def _parse_single_sheet(ws: openpyxl.worksheet.worksheet.Worksheet, grade_level: str) -> ParsedMasterSheet:
    parsed = ParsedMasterSheet(sheet_name=ws.title, grade_level=grade_level)
    row_iter = ws.iter_rows(values_only=True)

    try:
        row1 = next(row_iter)
    except StopIteration:
        parsed.warnings.append(f"Sheet '{ws.title}' kosong.")
        return parsed

    try:
        row2 = next(row_iter)
    except StopIteration:
        parsed.warnings.append(f"Sheet '{ws.title}' tidak memiliki baris header mapel (baris 2).")
        return parsed

    # Identify fixed identity columns from row 1 (defaults: A=0, B=1, C=2, D=3)
    id_cols: dict[str, int] = {}
    for idx, val in enumerate(row1):
        label = normalize_whitespace(str(val)).lower() if val is not None else ""
        if label == "no":
            id_cols["no"] = idx
        elif label == "kode peserta":
            id_cols["participant_code"] = idx
        elif label == "nama lengkap":
            id_cols["full_name"] = idx
        elif label == "kelas":
            id_cols["class_label"] = idx

    code_col = id_cols.get("participant_code", 1)
    name_col = id_cols.get("full_name", 2)
    class_col = id_cols.get("class_label", 3)
    first_subject_col = max(code_col, name_col, class_col) + 1

    seen_subject_keys: set[str] = set()
    for col_idx in range(first_subject_col, len(row2)):
        raw_hdr = row2[col_idx]
        if raw_hdr is None:
            continue
        raw_str = str(raw_hdr)
        cleaned = normalize_whitespace(raw_str)
        if not cleaned:
            continue
        was_trimmed = raw_str != cleaned
        if was_trimmed:
            parsed.trimmed_headers.append((raw_str, cleaned))
        canonical = normalize_subject_key(cleaned)
        if canonical in seen_subject_keys:
            parsed.warnings.append(
                f"Sheet '{ws.title}': header mapel duplikat '{cleaned}' di kolom {col_idx + 1} dilewati."
            )
            continue
        seen_subject_keys.add(canonical)
        parsed.subjects.append(
            MasterSubjectColumn(
                col_index=col_idx,
                raw_header=raw_str,
                display_name=cleaned,
                canonical_key=canonical,
                was_trimmed=was_trimmed,
            )
        )

    seen_codes: set[str] = set()
    sort_order = 0

    for row_number, row_values in enumerate(row_iter, start=3):
        if not row_values:
            continue

        raw_code = row_values[code_col] if code_col < len(row_values) else None
        raw_name = row_values[name_col] if name_col < len(row_values) else None
        raw_class = row_values[class_col] if class_col < len(row_values) else None

        participant_code = normalize_participant_code(raw_code)
        full_name = "" if raw_name is None else str(raw_name)
        _normalized_class_label, class_name, exam_shift = parse_class_label(raw_class)
        # Keep the displayed class label exactly as supplied in the Master.
        # `class_name` remains normalized for matching and anomaly checks.
        class_label_raw = "" if raw_class is None else str(raw_class)

        # Skip trailing empty rows
        if not participant_code and not normalize_whitespace(full_name):
            continue

        sort_order += 1

        if is_anomalous_participant_code(participant_code):
            parsed.anomalies.append(
                MasterAnomaly(
                    sheet_name=ws.title,
                    grade_level=grade_level,
                    row_number=row_number,
                    kind="ANOMALOUS_PARTICIPANT_CODE",
                    value=participant_code,
                    student_name=full_name,
                    message=(
                        f"Kode Peserta non-numerik '{participant_code}' pada baris {row_number} "
                        f"({full_name}) — indikasi korupsi Find & Replace manual."
                    ),
                )
            )

        if is_anomalous_class_name(class_name):
            parsed.anomalies.append(
                MasterAnomaly(
                    sheet_name=ws.title,
                    grade_level=grade_level,
                    row_number=row_number,
                    kind="ANOMALOUS_CLASS_NAME",
                    value=class_name,
                    student_name=full_name,
                    message=(
                        f"Nama kelas mencurigakan '{class_name}' pada baris {row_number} "
                        f"({full_name}) mengandung token 'TU'."
                    ),
                )
            )

        if participant_code in seen_codes:
            parsed.anomalies.append(
                MasterAnomaly(
                    sheet_name=ws.title,
                    grade_level=grade_level,
                    row_number=row_number,
                    kind="DUPLICATE_PARTICIPANT_CODE",
                    value=participant_code,
                    student_name=full_name,
                    message=(
                        f"Kode Peserta duplikat '{participant_code}' pada baris {row_number} ({full_name})."
                    ),
                )
            )
        else:
            seen_codes.add(participant_code)

        scores: dict[str, MasterCellValue] = {}
        for subj in parsed.subjects:
            if subj.col_index >= len(row_values):
                continue
            cell_val = row_values[subj.col_index]
            if cell_val is None:
                continue
            if isinstance(cell_val, str):
                stripped = cell_val.strip()
                if not stripped:
                    # Whitespace-only cell (e.g. ' ') treated as genuinely empty (not taken)
                    parsed.whitespace_score_cells += 1
                    continue
                if stripped.upper() == "TU":
                    scores[subj.canonical_key] = MasterCellValue(status="TU", score_value=None)
                    parsed.tu_cell_count += 1
                    continue
            try:
                num = parse_decimal_value(cell_val)
            except ValueError:
                parsed.warnings.append(
                    f"Sheet '{ws.title}' baris {row_number} mapel '{subj.display_name}': "
                    f"nilai tidak dikenali {cell_val!r}, diabaikan."
                )
                continue
            if num is not None:
                scores[subj.canonical_key] = MasterCellValue(status="SCORED", score_value=num)
                parsed.scored_cell_count += 1

        parsed.students.append(
            MasterStudentRow(
                row_number=row_number,
                sort_order=sort_order,
                participant_code=participant_code,
                full_name=full_name,
                full_name_norm=normalize_name(full_name),
                class_label_raw=class_label_raw,
                class_name=class_name,
                exam_shift=exam_shift,
                scores=scores,
            )
        )

    return parsed


def parse_master_xlsx(
    source: Path | str | bytes,
    filename: str | None = None,
) -> ParsedMasterWorkbook:
    """Parse an existing Master `.xlsx` workbook (sheets `KELAS X`, `KELAS XI`, `KELAS XII`)."""
    if isinstance(source, bytes):
        resolved_name = filename or "master.xlsx"
        wb = openpyxl.load_workbook(BytesIO(source), data_only=True, read_only=True)
    else:
        path = Path(source)
        resolved_name = filename or path.name
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)

    result = ParsedMasterWorkbook(filename=resolved_name)
    try:
        for sheet_name in wb.sheetnames:
            norm_title = normalize_whitespace(sheet_name).upper()
            grade = _SHEET_GRADE_MAP.get(norm_title)
            if not grade:
                result.warnings.append(
                    f"Sheet '{sheet_name}' dilewati karena bukan KELAS X / KELAS XI / KELAS XII."
                )
                continue
            ws = wb[sheet_name]
            result.sheets.append(_parse_single_sheet(ws, grade))
    finally:
        wb.close()

    if not result.sheets:
        raise ValueError(
            "Workbook Master tidak memiliki sheet valid ('KELAS X', 'KELAS XI', atau 'KELAS XII')."
        )

    return result


def commit_master_import(
    conn: sqlite3.Connection,
    session_id: int,
    parsed: ParsedMasterWorkbook,
    *,
    include_scores: bool = False,
) -> dict[str, int]:
    """Persist parsed Master `.xlsx` students, subjects, and optionally existing scores.

    When `include_scores=False` (default), only student roster & subject structure are imported
    so real scores come strictly from CBT `.xls` uploads.
    When `include_scores=True`, existing scores are marked `source_type='MASTER_IMPORT'` so the
    conversion engine can bypass them and avoid double-conversion.
    """
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    students_imported = 0
    subjects_imported = 0
    scores_imported = 0
    tu_imported = 0
    snapshot_id: int | None = None

    with transaction(conn):
        if session_has_data(conn, session_id):
            snapshot_id = create_snapshot(
                conn,
                session_id,
                f"Sebelum import Master {parsed.filename}",
                commit=False,
            )

        batch_cur = conn.execute(
            """
            INSERT INTO import_batches (
                session_id, batch_type, snapshot_id, file_count, matched_count, created_at
            ) VALUES (?, 'MASTER_XLSX', ?, 1, ?, ?)
            """,
            (session_id, snapshot_id, parsed.total_students, now),
        )
        batch_id = int(batch_cur.lastrowid)

        for sheet in parsed.sheets:
            subject_id_map: dict[str, int] = {}
            for order_idx, subj in enumerate(sheet.subjects, start=1):
                conn.execute(
                    """
                    INSERT INTO subjects (
                        session_id, grade_level, canonical_key, display_name, sort_order, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT (session_id, grade_level, canonical_key) DO UPDATE SET
                        display_name = excluded.display_name,
                        sort_order   = excluded.sort_order
                    """,
                    (session_id, sheet.grade_level, subj.canonical_key, subj.display_name, order_idx, now),
                )
                row = conn.execute(
                    """
                    SELECT id FROM subjects
                    WHERE session_id = ? AND grade_level = ? AND canonical_key = ?
                    """,
                    (session_id, sheet.grade_level, subj.canonical_key),
                ).fetchone()
                subject_id_map[subj.canonical_key] = int(row["id"])
                subjects_imported += 1

            for stu in sheet.students:
                conn.execute(
                    """
                    INSERT INTO students (
                        session_id, grade_level, participant_code, full_name, full_name_norm,
                        class_label_raw, class_name, exam_shift, sort_order, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (session_id, grade_level, participant_code) DO UPDATE SET
                        full_name       = excluded.full_name,
                        full_name_norm  = excluded.full_name_norm,
                        class_label_raw = excluded.class_label_raw,
                        class_name      = excluded.class_name,
                        exam_shift      = excluded.exam_shift,
                        sort_order      = excluded.sort_order
                    """,
                    (
                        session_id,
                        sheet.grade_level,
                        stu.participant_code,
                        stu.full_name,
                        stu.full_name_norm,
                        stu.class_label_raw,
                        stu.class_name,
                        stu.exam_shift,
                        stu.sort_order,
                        now,
                    ),
                )
                stu_row = conn.execute(
                    """
                    SELECT id FROM students
                    WHERE session_id = ? AND grade_level = ? AND participant_code = ?
                    """,
                    (session_id, sheet.grade_level, stu.participant_code),
                ).fetchone()
                student_id = int(stu_row["id"])
                students_imported += 1

                if include_scores:
                    for subj_key, cell in stu.scores.items():
                        subj_id = subject_id_map.get(subj_key)
                        if subj_id is None:
                            continue
                        score_str = (
                            decimal_to_clean_str(cell.score_value)
                            if cell.status == "SCORED" and cell.score_value is not None
                            else None
                        )
                        conn.execute(
                            """
                            INSERT INTO scores (
                                session_id, student_id, subject_id, status, score_real,
                                source_type, last_batch_id, updated_at
                            ) VALUES (?, ?, ?, ?, ?, 'MASTER_IMPORT', ?, ?)
                            ON CONFLICT (student_id, subject_id) DO UPDATE SET
                                status        = excluded.status,
                                score_real    = excluded.score_real,
                                source_type   = excluded.source_type,
                                last_batch_id = excluded.last_batch_id,
                                updated_at    = excluded.updated_at
                            """,
                            (session_id, student_id, subj_id, cell.status, score_str, batch_id, now),
                        )
                        if cell.status == "TU":
                            tu_imported += 1
                        else:
                            scores_imported += 1

            conn.execute(
                """
                INSERT INTO import_batch_files (
                    batch_id, filename, detected_grade, detected_subject, summary_json
                ) VALUES (?, ?, ?, NULL, ?)
                """,
                (
                    batch_id,
                    parsed.filename,
                    sheet.grade_level,
                    json.dumps(
                        {
                            "sheet_name": sheet.sheet_name,
                            "students": len(sheet.students),
                            "subjects": len(sheet.subjects),
                            "anomalies": len(sheet.anomalies),
                            "include_scores": include_scores,
                        }
                    ),
                ),
            )

    return {
        "batch_id": batch_id,
        "snapshot_id": snapshot_id,
        "students_imported": students_imported,
        "subjects_imported": subjects_imported,
        "scores_imported": scores_imported,
        "tu_imported": tu_imported,
    }
