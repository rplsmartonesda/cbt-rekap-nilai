"""Parser for All-in-One CBT `.xls` (BIFF8) score export files using `xlrd`."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

import xlrd

from app.services.normalization import (
    extract_grade_and_subject_from_title,
    extract_grade_from_class,
    is_anomalous_participant_code,
    normalize_name,
    normalize_participant_code,
    normalize_subject_key,
    normalize_whitespace,
    parse_class_label,
    parse_decimal_value,
)

ScoreStatus = Literal["SCORED", "TU"]

_DOWNLOAD_TS_RE = re.compile(
    r"tanggal\s*:\s*(\d{2}-\d{2}-\d{4})\s*,?\s*pukul\s*:\s*(\d{2}:\d{2}:\d{2})",
    re.IGNORECASE,
)


@dataclass(slots=True)
class ParsedCbtStudentRow:
    row_number: int  # 1-based Excel row number
    seq_no: int | None
    participant_code: str
    full_name: str
    full_name_norm: str
    class_label_raw: str
    class_name: str
    exam_shift: str | None
    grade_from_class: str | None
    status: ScoreStatus
    score_real: Decimal | None


@dataclass(slots=True)
class ParsedCbtFile:
    filename: str
    sheet_name: str
    title_raw: str
    detected_grade: str | None
    title_grade: str | None
    class_majority_grade: str | None
    detected_subject: str
    detected_subject_key: str
    cbt_exported_at: str | None
    cbt_exported_raw: str | None
    rows: list[ParsedCbtStudentRow] = field(default_factory=list)
    total_rows: int = 0
    scored_count: int = 0
    tu_count: int = 0
    zero_score_count: int = 0
    decimal_score_count: int = 0
    anomalous_codes: list[dict[str, object]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _find_header_row(sheet: xlrd.sheet.Sheet) -> tuple[int, dict[str, int]]:
    """Locate the table header row and map required column indices."""
    scan_limit = min(sheet.nrows, 20)
    for row_idx in range(scan_limit):
        col_map: dict[str, int] = {}
        for col_idx in range(sheet.ncols):
            val = normalize_whitespace(str(sheet.cell_value(row_idx, col_idx))).lower()
            if val == "no":
                col_map["no"] = col_idx
            elif val == "kode peserta":
                col_map["participant_code"] = col_idx
            elif val == "nama lengkap":
                col_map["full_name"] = col_idx
            elif val == "kelas":
                col_map["class_label"] = col_idx
            elif val == "nilai":
                col_map["score"] = col_idx

        if {"participant_code", "full_name", "class_label", "score"}.issubset(col_map):
            return row_idx, col_map

    raise ValueError(
        "Header tabel CBT tidak ditemukan (diharapkan kolom: Kode Peserta, Nama Lengkap, Kelas, Nilai)."
    )


def _extract_download_timestamp(sheet: xlrd.sheet.Sheet, header_row: int) -> tuple[str | None, str | None]:
    """Scan rows above header for the 'Diunduh pada Tanggal : ...' metadata line."""
    for r in range(header_row):
        for c in range(min(sheet.ncols, 5)):
            raw = normalize_whitespace(str(sheet.cell_value(r, c)))
            if not raw:
                continue
            m = _DOWNLOAD_TS_RE.search(raw)
            if m:
                date_str, time_str = m.group(1), m.group(2)
                try:
                    dt = datetime.strptime(f"{date_str} {time_str}", "%d-%m-%Y %H:%M:%S")
                    return dt.isoformat(timespec="seconds"), raw
                except ValueError:
                    return None, raw
    return None, None


def _extract_title(sheet: xlrd.sheet.Sheet, header_row: int) -> str:
    """Return the first non-empty text cell above the table header (typically Row 0, Col 0)."""
    for r in range(header_row):
        for c in range(min(sheet.ncols, 5)):
            raw = normalize_whitespace(str(sheet.cell_value(r, c)))
            if raw:
                return raw
    return ""


def _parse_seq_no(cell: xlrd.sheet.Cell) -> int | None:
    if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return None
    if cell.ctype == xlrd.XL_CELL_NUMBER:
        return int(round(cell.value))
    text = str(cell.value).strip()
    if text.isdigit():
        return int(text)
    return None


def parse_cbt_xls(
    source: Path | str | bytes,
    filename: str | None = None,
) -> ParsedCbtFile:
    """Parse a single CBT `.xls` file into structured student score records.

    Uses `xlrd.open_workbook(..., ignore_workbook_corruption=True)` to handle
    All-in-One CBT exports that ship with a known non-fatal corrupt BIFF header.
    """
    if isinstance(source, bytes):
        resolved_name = filename or "upload.xls"
        workbook = xlrd.open_workbook(file_contents=source, ignore_workbook_corruption=True)
    else:
        path = Path(source)
        resolved_name = filename or path.name
        workbook = xlrd.open_workbook(filename=str(path), ignore_workbook_corruption=True)

    if workbook.nsheets == 0:
        raise ValueError(f"File '{resolved_name}' tidak memiliki worksheet.")

    sheet = workbook.sheet_by_index(0)
    header_row, col_map = _find_header_row(sheet)
    title_raw = _extract_title(sheet, header_row)
    title_grade, detected_subject = extract_grade_and_subject_from_title(title_raw)
    cbt_exported_at, cbt_exported_raw = _extract_download_timestamp(sheet, header_row)

    warnings: list[str] = []
    if not title_raw:
        warnings.append("Baris judul file tidak ditemukan; tingkat kelas dan nama mapel perlu diperiksa manual.")
    elif not title_grade:
        warnings.append(
            f"Judul '{title_raw}' tidak memiliki akhiran tingkat kelas standar (X/XI/XII)."
        )
    if not detected_subject:
        warnings.append(
            f"Nama mata pelajaran tidak terdeteksi dari judul '{title_raw}'; silakan pilih manual di Preview."
        )

    rows: list[ParsedCbtStudentRow] = []
    grade_counter: Counter[str] = Counter()
    scored_count = 0
    tu_count = 0
    zero_score_count = 0
    decimal_score_count = 0
    anomalous_codes: list[dict[str, object]] = []

    no_col = col_map.get("no")
    code_col = col_map["participant_code"]
    name_col = col_map["full_name"]
    class_col = col_map["class_label"]
    score_col = col_map["score"]

    for r in range(header_row + 1, sheet.nrows):
        code_cell = sheet.cell(r, code_col)
        name_cell = sheet.cell(r, name_col)
        class_cell = sheet.cell(r, class_col)
        score_cell = sheet.cell(r, score_col)

        participant_code = normalize_participant_code(
            None if code_cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK) else code_cell.value
        )
        full_name = normalize_whitespace(
            "" if name_cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK) else str(name_cell.value)
        )
        class_label_raw, class_name, exam_shift = parse_class_label(
            None if class_cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK) else class_cell.value
        )

        # Skip trailing or blank separator rows
        if not participant_code and not full_name:
            continue

        grade_from_class = extract_grade_from_class(class_name)
        if grade_from_class:
            grade_counter[grade_from_class] += 1

        if is_anomalous_participant_code(participant_code):
            anomalous_codes.append(
                {
                    "row_number": r + 1,
                    "participant_code": participant_code,
                    "full_name": full_name,
                    "class_name": class_name,
                }
            )

        status: ScoreStatus
        score_real: Decimal | None

        if score_cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
            status = "TU"
            score_real = None
            tu_count += 1
        else:
            raw_val = score_cell.value
            if isinstance(raw_val, str) and not raw_val.strip():
                status = "TU"
                score_real = None
                tu_count += 1
            elif isinstance(raw_val, str) and raw_val.strip().upper() == "TU":
                status = "TU"
                score_real = None
                tu_count += 1
            else:
                try:
                    parsed_score = parse_decimal_value(raw_val)
                except ValueError:
                    warnings.append(
                        f"Baris {r + 1} ({participant_code} / {full_name}): nilai tidak dikenali {raw_val!r}, diperlakukan sebagai TU."
                    )
                    status = "TU"
                    score_real = None
                    tu_count += 1
                else:
                    if parsed_score is None:
                        status = "TU"
                        score_real = None
                        tu_count += 1
                    else:
                        status = "SCORED"
                        score_real = parsed_score
                        scored_count += 1
                        if parsed_score == 0:
                            zero_score_count += 1
                        if parsed_score != parsed_score.to_integral_value():
                            decimal_score_count += 1

        seq_no = _parse_seq_no(sheet.cell(r, no_col)) if no_col is not None else None
        rows.append(
            ParsedCbtStudentRow(
                row_number=r + 1,
                seq_no=seq_no,
                participant_code=participant_code,
                full_name=full_name,
                full_name_norm=normalize_name(full_name),
                class_label_raw=class_label_raw,
                class_name=class_name,
                exam_shift=exam_shift,
                grade_from_class=grade_from_class,
                status=status,
                score_real=score_real,
            )
        )

    # Cross-check title grade vs column D class prefix grade
    class_majority_grade: str | None = (
        grade_counter.most_common(1)[0][0] if grade_counter else None
    )
    if len(grade_counter) > 1:
        dist = ", ".join(f"{g}: {cnt}" for g, cnt in grade_counter.most_common())
        warnings.append(
            f"Kolom Kelas memuat lebih dari satu tingkat kelas ({dist}); periksa data siswa."
        )

    if title_grade and class_majority_grade and title_grade != class_majority_grade:
        warnings.append(
            f"Ketidakcocokan tingkat kelas: judul menunjukkan '{title_grade}', "
            f"sedangkan mayoritas kolom Kelas menunjukkan '{class_majority_grade}'. "
            "Harap verifikasi sebelum merge."
        )
        detected_grade = title_grade
    elif title_grade:
        detected_grade = title_grade
    elif class_majority_grade:
        detected_grade = class_majority_grade
        warnings.append(
            f"Tingkat kelas '{class_majority_grade}' disimpulkan dari kolom Kelas karena judul tidak standar."
        )
    else:
        detected_grade = None
        warnings.append("Tingkat kelas tidak dapat dideteksi dari judul maupun kolom Kelas.")

    return ParsedCbtFile(
        filename=resolved_name,
        sheet_name=sheet.name,
        title_raw=title_raw,
        detected_grade=detected_grade,
        title_grade=title_grade,
        class_majority_grade=class_majority_grade,
        detected_subject=detected_subject,
        detected_subject_key=normalize_subject_key(detected_subject),
        cbt_exported_at=cbt_exported_at,
        cbt_exported_raw=cbt_exported_raw,
        rows=rows,
        total_rows=len(rows),
        scored_count=scored_count,
        tu_count=tu_count,
        zero_score_count=zero_score_count,
        decimal_score_count=decimal_score_count,
        anomalous_codes=anomalous_codes,
        warnings=warnings,
    )


_GRADE_ORDER = {"X": 0, "XI": 1, "XII": 2}
_GRADE_WARNING_PREFIXES = (
    "Kolom Kelas memuat lebih dari satu tingkat",
    "Ketidakcocokan tingkat kelas",
    "Tingkat kelas '",
    "Tingkat kelas tidak dapat dideteksi",
    "Judul '",
)


def split_parsed_by_grade(parsed: ParsedCbtFile) -> list[ParsedCbtFile]:
    """Split a CBT file whose `Kelas` column spans several grade levels (X/XI/XII).

    Some subjects (e.g. Pendidikan Agama per agama) are exported as ONE `.xls`
    containing students from all grades. Each grade becomes its own virtual file
    so it maps to its own subject column per grade. Rows whose class prefix is
    unreadable follow the majority grade. Single-grade files are returned as-is.
    """
    grades = {r.grade_from_class for r in parsed.rows if r.grade_from_class}
    if len(grades) <= 1:
        return [parsed]

    majority = parsed.class_majority_grade or sorted(grades, key=lambda g: _GRADE_ORDER.get(g, 9))[0]
    buckets: dict[str, list[ParsedCbtStudentRow]] = {g: [] for g in grades}
    for row in parsed.rows:
        buckets[row.grade_from_class or majority].append(row)

    dist = ", ".join(
        f"{g}: {len(buckets[g])}" for g in sorted(buckets, key=lambda g: _GRADE_ORDER.get(g, 9))
    )
    base_warnings = [w for w in parsed.warnings if not w.startswith(_GRADE_WARNING_PREFIXES)]
    result: list[ParsedCbtFile] = []
    for g in sorted(buckets, key=lambda g: _GRADE_ORDER.get(g, 9)):
        rows = buckets[g]
        row_numbers = {r.row_number for r in rows}
        scored = [r for r in rows if r.status == "SCORED"]
        result.append(
            ParsedCbtFile(
                filename=f"{parsed.filename} [KELAS {g}]",
                sheet_name=parsed.sheet_name,
                title_raw=parsed.title_raw,
                detected_grade=g,
                title_grade=parsed.title_grade,
                class_majority_grade=g,
                detected_subject=parsed.detected_subject,
                detected_subject_key=parsed.detected_subject_key,
                cbt_exported_at=parsed.cbt_exported_at,
                cbt_exported_raw=parsed.cbt_exported_raw,
                rows=rows,
                total_rows=len(rows),
                scored_count=len(scored),
                tu_count=len(rows) - len(scored),
                zero_score_count=sum(1 for r in scored if r.score_real == 0),
                decimal_score_count=sum(
                    1 for r in scored if r.score_real != r.score_real.to_integral_value()
                ),
                anomalous_codes=[
                    a for a in parsed.anomalous_codes if a.get("row_number") in row_numbers
                ],
                warnings=[
                    f"File memuat beberapa tingkat kelas ({dist}); otomatis dipisah per tingkat — "
                    f"bagian ini khusus KELAS {g}.",
                    *base_warnings,
                ],
            )
        )
    return result


def parse_cbt_xls_split(
    source: Path | str | bytes,
    filename: str | None = None,
) -> list[ParsedCbtFile]:
    """Parse one `.xls` and return 1 item per grade level found in its `Kelas` column."""
    return split_parsed_by_grade(parse_cbt_xls(source, filename=filename))
