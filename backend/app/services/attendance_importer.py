"""Read the school's attendance workbook, whose dates span exam columns."""

from __future__ import annotations

import re
from datetime import date, datetime
from io import BytesIO
from typing import TypedDict
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

import openpyxl
from openpyxl.utils.datetime import from_excel
from openpyxl.utils.exceptions import InvalidFileException

from app.services.normalization import (
    extract_grade_from_class,
    normalize_name,
    normalize_participant_code,
    normalize_whitespace,
    parse_class_label,
)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ABSENT_MARKS = {
    "-", "–", "—", "TU", "TIDAK HADIR", "ABSEN", "A", "ALPA", "ALPHA",
    "S", "SAKIT", "I", "IZIN", "IJIN",
}
PRESENT_MARKS = {"H", "HADIR", "✓", "✔"}
NAME_HEADERS = {"NAMA", "NAMA SISWA", "NAMA LENGKAP", "NAMA PESERTA"}
CODE_HEADERS = ("USERNAME", "KODE PESERTA", "NISN", "NIS")
DATE_PATTERN = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})$")


class ExamColumn(TypedDict):
    date: str
    subject: str


class AttendanceStudent(TypedDict):
    name: str
    class_name: str
    grade: str
    code: str
    note: str
    marks: dict[str, str]


class AttendanceSheet(TypedDict):
    name: str
    exams: dict[str, ExamColumn]
    students: list[AttendanceStudent]


def _text(value: object) -> str:
    return normalize_whitespace(str(value)) if value is not None else ""


def _date(value: object, epoch: datetime) -> str:
    try:
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, (int, float)) and 20_000 <= value <= 80_000:
            return from_excel(value, epoch).date().isoformat()
        text = _text(value)
        match = DATE_PATTERN.fullmatch(text)
        if match:
            day, month, year = map(int, match.groups())
            return date(year + 2000 if year < 100 else year, month, day).isoformat()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text).isoformat()
    except (ValueError, OverflowError):
        pass
    return ""


def _parse_sheet(ws, epoch: datetime) -> AttendanceSheet | None:
    rows = ws.iter_rows(
        max_row=min(ws.max_row or 20_001, 20_001),
        max_col=min(ws.max_column or 128, 128),
        values_only=True,
    )
    for row_number, header in enumerate(rows, start=1):
        if row_number > 30:
            return None
        labels = {normalize_name(_text(value)): col for col, value in enumerate(header) if value is not None}
        name_col = next((col for label, col in labels.items() if label in NAME_HEADERS), None)
        if name_col is not None and "KELAS" in labels:
            break
    else:
        return None

    class_col = labels["KELAS"]
    code_col = next((labels[label] for label in CODE_HEADERS if label in labels), None)
    note_col = labels.get("KETERANGAN")
    dates = {col: parsed for col, value in enumerate(header) if (parsed := _date(value, epoch))}
    if not dates:
        return None

    next_row = next(rows, None)
    if next_row is None:
        return None
    daily = bool(extract_grade_from_class(_text(next_row[class_col])))
    exams: dict[str, ExamColumn] = {}
    exam_date = ""
    for col, value in enumerate(header):
        if daily:
            if col in dates:
                exams[str(col)] = {"date": dates[col], "subject": ""}
            continue
        if col in dates:
            exam_date = dates[col]
        elif value is not None:
            exam_date = ""
        subject = _text(next_row[col])
        if exam_date and subject:
            exams[str(col)] = {"date": exam_date, "subject": subject}
    if not exams:
        return None

    def read_student(row: tuple) -> AttendanceStudent | None:
        name = _text(row[name_col])
        _, class_name, _ = parse_class_label(row[class_col])
        grade = extract_grade_from_class(class_name)
        if not name or not grade:
            return None
        return {
            "name": name,
            "class_name": class_name,
            "grade": grade,
            "code": normalize_participant_code(row[code_col]) if code_col is not None else "",
            "note": _text(row[note_col]) if note_col is not None else "",
            "marks": {col: mark for col in exams if (mark := _text(row[int(col)]))},
        }

    students: list[AttendanceStudent] = []
    if daily and (student := read_student(next_row)):
        students.append(student)
    for row_number, row in enumerate(rows, start=row_number + 2):
        if row_number > 20_000 and any(value is not None for value in row):
            raise ValueError(f"Sheet '{ws.title}' melebihi batas 20.000 baris.")
        if student := read_student(row):
            students.append(student)
    return {"name": ws.title, "exams": exams, "students": students}


def parse_attendance_xlsx(content: bytes) -> list[AttendanceSheet]:
    if not content or len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("Pilih file ketidakhadiran .xlsx berukuran maksimal 10 MB.")
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 100 * 1024 * 1024:
                raise ValueError("Isi workbook ketidakhadiran terlalu besar.")
        workbook = openpyxl.load_workbook(BytesIO(content), read_only=True, data_only=True, keep_links=False)
        try:
            sheets = [parsed for ws in workbook.worksheets if (parsed := _parse_sheet(ws, workbook.epoch))]
        finally:
            workbook.close()
    except (BadZipFile, InvalidFileException, KeyError, OSError, ParseError) as exc:
        raise ValueError("File Excel ketidakhadiran tidak dapat dibaca.") from exc
    if not any(sheet["students"] for sheet in sheets):
        raise ValueError("Data ketidakhadiran tidak ditemukan. Gunakan sheet dengan kolom Nama, Kelas, dan tanggal ujian.")
    return sheets
