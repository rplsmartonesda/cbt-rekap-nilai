"""Compare uploaded attendance with persisted CBT scores."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from typing import Any

from app.services.attendance_importer import ABSENT_MARKS, PRESENT_MARKS, AttendanceStudent
from app.services.normalization import DEFAULT_SUBJECT_ALIASES, normalize_name, normalize_subject_key
from app.services.religion_subjects import is_religion_subject

STATUS_LABELS = {
    "MATCHED": "Cocok",
    "CBT_ONLY": "TU hanya di CBT",
    "FILE_ONLY": "Absen hanya di file",
    "REVIEW": "Perlu dicek",
}

# Abbreviations used by the attendance workbook and the school's CBT Master.
_SCHOOL_ALIASES = {
    "B & KONSELING": "BK",
    "KODING & K. ARTIFISIAL": "KKA",
    "PROYEK IPAS": "IPAS",
    "PEND. AGAMA & B.P.": "AGAMA",
    "PENDIDIKAN AGAMA & BUDI PEKERTI": "AGAMA",
    "PENJASKES": "PJOK",
    "SEJARA": "SEJARAH",
    "DASAR TEKNIK MESIN": "DT. MESIN",
    "DASAR TEKNIK OTOMOTIF": "DT. OTO",
    "DASAR PPLG": "PPLG",
    "DASAR KETENAGALISTRIKAN": "DT. KETENAGALISTRIKAN",
    "DASAR ELEKTRO": "DT. ELEKTRONIKA",
    "TP. BUBUT": "BUBUT",
    "TP. GERINDA": "GERINDA",
    "TP. FRAIS": "FRAIS",
    "TP. NON KONVENSIONAL": "TP. NON KONV.",
    "G. TEKNIK MANUFAKTUR": "MANUFAKTUR",
    "G. T. MANUFAKTUR": "MANUFAKTUR",
    "SIS. ELEKTRIKAL P.K. KR": "SIS. ELEKTRIKAL KR",
    "SIS. SASIS & P.TENAGA K.R.": "SASIS",
    "PRO. PERAWATAN BERKALA": "PPP. RAWATAN BERKALA KR",
    "P.P.P. RAWATAN BERKALA K.R.": "PPP. RAWATAN BERKALA KR",
    "SIS. ENGINE K.R.": "SIS. ENGINE",
    "KONV. ENERGI K.R.": "KONV. DAN PERAW.",
    "PEM. WEB": "WEB",
    "P. BERBASIS TEKS. G.M.": "TGM",
    "P. PERANGKAT BERGERAK": "BERGERAK",
    "INS. PENERANGAN & T.L.": "INST. PENERANGAN",
    "INS. PENERANGAN & T. LISTRIK": "INST. PENERANGAN",
    "S. PERATURAN & S. KENDALI": "STAND. PERATURAN",
    "INSTALASI MOTOR LISTRIK": "INST. MOTOR",
    "INST. MOTOR LISTRIK": "INST. MOTOR",
    "P. P. LISTRIK & MOTOR": "PER. P. LISTRIK",
    "P. P. LISTRIK, TENAGA, & MTR": "PERB. TENAGA DAN MOTOR",
    "G. TEKNIK ELEKTRONIKA": "G. ELEKTRONIKA",
    "S. KENDALI ELEK. & INDUSTRI": "SIS. KENDALI ELEK.",
    "PEM. PERB. P. ALAT E. INDUSTRI": "PEM. & PERB. ELEKTRONIKA",
    "PEM. SIST. EMBEDDED & KOM. DATA": "PEM. SIST. EMBEDDED",
    "P. RANG. ELEKTRONIKA": "P. RANG. ELEKT.",
    "GAMBAR TEKNIK": "G. TEKNIK",
    "TP. NC/CAM": "CNC",
    "TEKNIK OTOTRONIK": "OTOTRONIK",
    "ARTIFICIAL INTELLIGENT": "AI",
    "OTOMATISASI INDUSTRI": "OTOMASI INDUSTRI",
}


def _fold_subject(value: str) -> str:
    return re.sub(r"[\W_]+", "", value.upper())


_SUBJECT_EQUIVALENTS = {
    _fold_subject(label): _fold_subject(target)
    for label, target in (DEFAULT_SUBJECT_ALIASES | _SCHOOL_ALIASES).items()
}


def school_subject_key(value: str) -> str:
    """Normalize equivalent subject labels used by the school's workbooks."""
    if is_religion_subject(value):
        return "AGAMA"
    folded = _fold_subject(value)
    return _SUBJECT_EQUIVALENTS.get(folded, folded)


def list_tu_subjects(
    conn: sqlite3.Connection, session_id: int, grade: str
) -> dict[int, list[str]]:
    """Return the stored TU subjects, in recap order, for each student with a TU."""
    result: dict[int, list[str]] = defaultdict(list)
    for row in conn.execute(
        """
        SELECT s.student_id, sb.display_name FROM scores s
        JOIN subjects sb ON sb.id = s.subject_id AND sb.session_id = s.session_id
        WHERE s.session_id = ? AND sb.grade_level = ? AND s.status = 'TU'
        ORDER BY sb.sort_order, sb.id
        """,
        (session_id, grade),
    ):
        result[row["student_id"]].append(row["display_name"])
    return result


def _identity_key(name: str, class_name: str) -> tuple[str, str]:
    return normalize_name(name), normalize_name(class_name)


def _match_student(
    source: AttendanceStudent,
    by_code: dict[tuple[str, str], sqlite3.Row],
    by_identity: dict[tuple[str, str], list[sqlite3.Row]],
) -> tuple[sqlite3.Row | None, str]:
    identity = _identity_key(source["name"], source["class_name"])
    student = by_code.get((source["grade"], source["code"].upper()))
    if student is not None:
        if _identity_key(student["full_name"], student["class_name"]) != identity:
            return None, "Kode peserta ditemukan, tetapi nama atau kelas berbeda."
        return student, ""
    candidates = by_identity.get(identity, [])
    if len(candidates) == 1:
        return candidates[0], ""
    if candidates:
        return None, "Ada lebih dari satu siswa CBT dengan nama dan kelas ini."
    return None, "Siswa belum ditemukan di CBT."


def load_attendance_preview(conn: sqlite3.Connection, session_id: int) -> dict[str, Any] | None:
    uploaded = conn.execute(
        "SELECT revision, filename, records_json, uploaded_at FROM attendance_workbooks WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    if uploaded is None:
        return None

    sheets = json.loads(uploaded["records_json"])
    students = conn.execute(
        "SELECT id, grade_level, class_name, full_name, participant_code FROM students WHERE session_id = ?",
        (session_id,),
    ).fetchall()
    students_by_id = {s["id"]: s for s in students}
    by_code = {(s["grade_level"], s["participant_code"].upper()): s for s in students if s["participant_code"]}
    by_identity = defaultdict(list)
    for student in students:
        by_identity[_identity_key(student["full_name"], student["class_name"])].append(student)

    subjects = {
        s["id"]: s
        for s in conn.execute(
            "SELECT id, grade_level, display_name, canonical_key FROM subjects WHERE session_id = ?",
            (session_id,),
        )
    }
    exact_subjects = defaultdict(set)
    equivalent_subjects = defaultdict(set)
    for subject in subjects.values():
        for label in (subject["display_name"], subject["canonical_key"]):
            exact_subjects[(subject["grade_level"], normalize_subject_key(label))].add(subject["id"])
            equivalent_subjects[(subject["grade_level"], school_subject_key(label))].add(subject["id"])
    aliases = {
        (row["grade_level"], row["raw_name_norm"]): row["subject_id"]
        for row in conn.execute(
            "SELECT grade_level, raw_name_norm, subject_id FROM subject_aliases WHERE session_id = ?",
            (session_id,),
        )
        if row["subject_id"] in subjects and subjects[row["subject_id"]]["grade_level"] == row["grade_level"]
    }
    score_statuses = {
        (r["student_id"], r["subject_id"]): r["status"]
        for r in conn.execute("SELECT student_id, subject_id, status FROM scores WHERE session_id = ?", (session_id,))
    }

    rows: list[dict[str, Any]] = []
    by_exam = defaultdict(list)

    for sheet in sheets:
        exam_subjects: dict[tuple[str, str], set[int]] = {}
        for source in sheet["students"]:
            student, problem = _match_student(source, by_code, by_identity)
            grade = source["grade"]
            for col, exam in sheet["exams"].items():
                mark = source["marks"].get(col, "")
                subject_name = exam["subject"]
                key = (grade, col)
                if key not in exam_subjects:
                    exact_key = (grade, normalize_subject_key(subject_name))
                    alias = aliases.get(exact_key)
                    exam_subjects[key] = (
                        {alias} if alias is not None else
                        exact_subjects.get(exact_key) or equivalent_subjects.get((grade, school_subject_key(subject_name)), set())
                    ) if subject_name else set()
                candidates = exam_subjects[key]
                details = {
                    "grade": grade, "class_name": source["class_name"], "name": source["name"],
                    "code": source["code"], "subject": subject_name, "date": exam["date"],
                    "mark": mark, "note": source["note"], "sheet": sheet["name"],
                }
                if student is not None and len(candidates) == 1:
                    by_exam[(student["id"], next(iter(candidates)))].append(details)
                elif mark and normalize_name(mark) not in PRESENT_MARKS:
                    reason = problem
                    if not subject_name:
                        reason = f"{problem} Absen harian. Tanggal ujian belum tersedia di CBT untuk memastikan mapelnya.".strip()
                    elif not reason:
                        reason = "Mapel belum ditemukan di CBT." if not candidates else "Ada beberapa mapel CBT yang cocok."
                    rows.append(_result(details, "REVIEW", reason))

    pairs = set(by_exam) | {pair for pair, status in score_statuses.items() if status == "TU"}
    for pair in pairs:
        student_id, subject_id = pair
        student = students_by_id.get(student_id)
        subject = subjects.get(subject_id)
        if student is None or subject is None:
            continue
        status = score_statuses.get(pair)
        records = by_exam.get(pair, [])
        recorded_marks = [r for r in records if r["mark"] and normalize_name(r["mark"]) not in PRESENT_MARKS]
        if status != "TU" and not recorded_marks:
            continue
        if not records:
            details = {
                "grade": student["grade_level"], "class_name": student["class_name"], "name": student["full_name"],
                "code": student["participant_code"], "subject": subject["display_name"], "date": "",
                "mark": "", "note": "", "sheet": "",
            }
            rows.append(_result(details, "REVIEW", "TU di CBT. Siswa atau ujian belum terpetakan di file.", cbt_status=status))
            continue

        details = recorded_marks[0] if recorded_marks else records[0]
        if len(records) > 1:
            rows.append(_result(details, "REVIEW", "Ada beberapa catatan untuk siswa dan mapel ini di file.", cbt_status=status))
            continue
        mark = normalize_name(details["mark"])
        if mark in ABSENT_MARKS:
            if status == "TU":
                rows.append(_result(details, "MATCHED", "TU di CBT dan ada tanda absen untuk mapel ini.", cbt_status=status))
            else:
                reason = "CBT sudah memiliki nilai. Bisa jadi siswa mengikuti ujian susulan." if status else "Sel CBT kosong dan dapat ditandai TU."
                rows.append(_result(details, "FILE_ONLY", reason, cbt_status=status, pair=pair if status is None else None))
        elif mark and mark not in PRESENT_MARKS:
            rows.append(_result(details, "REVIEW", "Tanda kehadiran di file belum dikenali.", cbt_status=status))
        else:
            rows.append(_result(details, "CBT_ONLY", "TU di CBT dan tidak ada tanda absen di kolom ujian pada file.", cbt_status=status))

    rows.sort(key=lambda row: (row["grade"], row["class_name"], normalize_name(row["name"]), row["date"], row["subject"]))
    counts = Counter(row["status"] for row in rows)
    return {
        "revision": uploaded["revision"], "filename": uploaded["filename"], "uploaded_at": uploaded["uploaded_at"],
        "sheet_count": len(sheets), "student_count": sum(len(sheet["students"]) for sheet in sheets),
        "counts": {status: counts[status] for status in STATUS_LABELS}, "rows": rows,
    }


def _result(
    details: dict[str, Any],
    status: str,
    reason: str,
    *,
    cbt_status: str | None = None,
    pair: tuple[int, int] | None = None,
) -> dict[str, Any]:
    return {
        **details, "status": status, "status_label": STATUS_LABELS[status], "reason": reason,
        "cbt_status": cbt_status, "selection_key": f"{pair[0]}:{pair[1]}" if pair else None,
    }
