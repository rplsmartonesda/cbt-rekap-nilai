"""Two-stage Smart Merge Engine (dry-run preview & atomic commit with auto-snapshot)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from app.db.connection import transaction
from app.services.normalization import (
    DEFAULT_SUBJECT_ALIASES,
    VALID_GRADES,
    decimal_to_clean_str,
    is_anomalous_class_name,
    is_anomalous_participant_code,
    normalize_subject_key,
    normalize_whitespace,
)
from app.services.snapshot_service import create_snapshot
from app.services.religion_subjects import is_religion_subject
from app.services.xls_parser import ParsedCbtFile, ParsedCbtStudentRow

SubjectMatchSource = Literal[
    "user_override",
    "saved_alias",
    "exact",
    "default_alias",
    "new_subject",
    "unresolved",
]


@dataclass(slots=True)
class MergeFileOverride:
    """Optional proctor override from the Preview screen for a single uploaded file."""

    grade_level: str | None = None
    target_subject_id: int | None = None
    new_subject_name: str | None = None


@dataclass(slots=True)
class MergeOptions:
    add_new_students: bool = True
    auto_heal_codes: bool = True
    overwrite_manual: bool = False


@dataclass(slots=True)
class CodeHealItem:
    student_id: int
    full_name: str
    old_code: str
    new_code: str
    old_class: str | None = None
    new_class: str | None = None


@dataclass(slots=True)
class AmbiguousRowItem:
    row_number: int
    participant_code: str
    full_name: str
    class_name: str
    candidate_codes: list[str]


@dataclass(slots=True)
class NewStudentItem:
    row_number: int
    participant_code: str
    full_name: str
    class_label_raw: str
    class_name: str
    status: str
    score_real: str | None


@dataclass(slots=True)
class FileMergeReport:
    input_index: int
    filename: str
    grade_level: str | None
    detected_subject: str
    mapped_subject_id: int | None
    mapped_subject_name: str
    mapped_subject_key: str
    subject_match_source: SubjectMatchSource
    is_new_subject: bool
    cbt_exported_at: str | None
    total_rows: int = 0
    matched_count: int = 0
    matched_by_code: int = 0
    matched_by_name: int = 0
    new_scored: int = 0
    updated_followup: int = 0  # TU -> SCORED
    updated_score: int = 0  # SCORED -> SCORED (changed or MASTER_IMPORT upgraded)
    preserved_count: int = 0  # SCORED preserved when incoming is TU
    preserved_manual: int = 0  # MANUAL preserved when overwrite_manual=False
    new_tu: int = 0
    unchanged: int = 0
    new_students_count: int = 0
    code_heal_count: int = 0
    class_heal_count: int = 0
    ambiguous_count: int = 0
    unmatched_count: int = 0
    can_commit: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    code_heals: list[CodeHealItem] = field(default_factory=list)
    ambiguous_rows: list[AmbiguousRowItem] = field(default_factory=list)
    new_students: list[NewStudentItem] = field(default_factory=list)

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "filename": self.filename,
            "grade_level": self.grade_level,
            "detected_subject": self.detected_subject,
            "mapped_subject_id": self.mapped_subject_id if (self.mapped_subject_id or 0) > 0 else None,
            "mapped_subject_name": self.mapped_subject_name,
            "subject_match_source": self.subject_match_source,
            "is_new_subject": self.is_new_subject,
            "cbt_exported_at": self.cbt_exported_at,
            "total_rows": self.total_rows,
            "matched_count": self.matched_count,
            "matched_by_code": self.matched_by_code,
            "matched_by_name": self.matched_by_name,
            "new_scored": self.new_scored,
            "updated_followup": self.updated_followup,
            "updated_score": self.updated_score,
            "preserved_count": self.preserved_count,
            "preserved_manual": self.preserved_manual,
            "new_tu": self.new_tu,
            "unchanged": self.unchanged,
            "new_students_count": self.new_students_count,
            "code_heal_count": self.code_heal_count,
            "class_heal_count": self.class_heal_count,
            "ambiguous_count": self.ambiguous_count,
            "unmatched_count": self.unmatched_count,
            "warnings": self.warnings,
            "code_heals": [
                {
                    "student_id": h.student_id,
                    "full_name": h.full_name,
                    "old_code": h.old_code,
                    "new_code": h.new_code,
                    "old_class": h.old_class,
                    "new_class": h.new_class,
                }
                for h in self.code_heals
            ],
            "ambiguous_rows": [
                {
                    "row_number": a.row_number,
                    "participant_code": a.participant_code,
                    "full_name": a.full_name,
                    "class_name": a.class_name,
                    "candidate_codes": a.candidate_codes,
                }
                for a in self.ambiguous_rows
            ],
            "new_students": [
                {
                    "row_number": n.row_number,
                    "participant_code": n.participant_code,
                    "full_name": n.full_name,
                    "class_label_raw": n.class_label_raw,
                    "status": n.status,
                    "score_real": n.score_real,
                }
                for n in self.new_students
            ],
        }


@dataclass(slots=True)
class MergeBatchResult:
    session_id: int
    is_dry_run: bool
    can_commit: bool
    batch_id: int | None = None
    snapshot_id: int | None = None
    file_reports: list[FileMergeReport] = field(default_factory=list)
    total_files: int = 0
    total_matched: int = 0
    total_new_scored: int = 0
    total_updated_followup: int = 0
    total_updated_score: int = 0
    total_preserved: int = 0
    total_preserved_manual: int = 0
    total_new_tu: int = 0
    total_unchanged: int = 0
    total_new_students: int = 0
    total_code_heals: int = 0
    total_ambiguous: int = 0
    total_unmatched: int = 0


@dataclass(slots=True)
class _StudentState:
    id: int
    grade_level: str
    participant_code: str
    full_name: str
    full_name_norm: str
    class_label_raw: str
    class_name: str
    exam_shift: str | None
    sort_order: int


@dataclass(slots=True)
class _SubjectState:
    id: int
    grade_level: str
    canonical_key: str
    display_name: str
    sort_order: int


@dataclass(slots=True)
class _ScoreState:
    status: Literal["SCORED", "TU"]
    score_real: Decimal | None
    source_type: Literal["CBT_XLS", "MASTER_IMPORT", "MANUAL"]


class _SessionWorkspace:
    """In-memory mirror of a session's subjects, aliases, students, and scores.

    Used identically by dry-run `preview_merge` (read-only) and `commit_merge` (writes to SQLite)
    so preview counts match committed counts 1:1.
    """

    def __init__(self, conn: sqlite3.Connection, session_id: int) -> None:
        self.conn = conn
        self.session_id = session_id
        self._temp_subject_id = -1
        self._temp_student_id = -1

        self.subjects_by_id: dict[int, _SubjectState] = {}
        self.subjects_by_key: dict[tuple[str, str], _SubjectState] = {}
        self.max_subject_order: dict[str, int] = {g: 0 for g in VALID_GRADES}
        self.aliases: dict[tuple[str, str], int] = {}

        self.students_by_code: dict[tuple[str, str], _StudentState] = {}
        self.students_by_name: dict[tuple[str, str], list[_StudentState]] = {}
        self.max_student_order: dict[str, int] = {g: 0 for g in VALID_GRADES}

        self.scores: dict[tuple[int, int], _ScoreState] = {}

        self._load()

    def _load(self) -> None:
        for r in self.conn.execute(
            "SELECT * FROM subjects WHERE session_id = ? ORDER BY sort_order, id",
            (self.session_id,),
        ).fetchall():
            subj = _SubjectState(
                id=int(r["id"]),
                grade_level=str(r["grade_level"]),
                canonical_key=str(r["canonical_key"]),
                display_name=str(r["display_name"]),
                sort_order=int(r["sort_order"]),
            )
            self._register_subject(subj)

        for r in self.conn.execute(
            "SELECT grade_level, raw_name_norm, subject_id FROM subject_aliases WHERE session_id = ?",
            (self.session_id,),
        ).fetchall():
            self.aliases[(str(r["grade_level"]), str(r["raw_name_norm"]))] = int(r["subject_id"])

        for r in self.conn.execute(
            "SELECT * FROM students WHERE session_id = ? ORDER BY sort_order, id",
            (self.session_id,),
        ).fetchall():
            stu = _StudentState(
                id=int(r["id"]),
                grade_level=str(r["grade_level"]),
                participant_code=str(r["participant_code"]),
                full_name=str(r["full_name"]),
                full_name_norm=str(r["full_name_norm"]),
                class_label_raw=str(r["class_label_raw"]),
                class_name=str(r["class_name"]),
                exam_shift=r["exam_shift"],
                sort_order=int(r["sort_order"]),
            )
            self._register_student(stu)

        for r in self.conn.execute(
            "SELECT student_id, subject_id, status, score_real, source_type FROM scores WHERE session_id = ?",
            (self.session_id,),
        ).fetchall():
            self.scores[(int(r["student_id"]), int(r["subject_id"]))] = _ScoreState(
                status=r["status"],
                score_real=Decimal(r["score_real"]) if r["score_real"] is not None else None,
                source_type=r["source_type"],
            )

    def _register_subject(self, subj: _SubjectState) -> None:
        self.subjects_by_id[subj.id] = subj
        self.subjects_by_key[(subj.grade_level, subj.canonical_key)] = subj
        if subj.sort_order > self.max_subject_order.get(subj.grade_level, 0):
            self.max_subject_order[subj.grade_level] = subj.sort_order

    def _register_student(self, stu: _StudentState) -> None:
        if stu.participant_code:
            self.students_by_code[(stu.grade_level, stu.participant_code)] = stu
        self.students_by_name.setdefault((stu.grade_level, stu.full_name_norm), []).append(stu)
        if stu.sort_order > self.max_student_order.get(stu.grade_level, 0):
            self.max_student_order[stu.grade_level] = stu.sort_order

    def resolve_or_create_subject(
        self,
        grade_level: str,
        raw_subject_name: str,
        override: MergeFileOverride | None,
        *,
        persist: bool,
        now: str,
    ) -> tuple[_SubjectState | None, SubjectMatchSource, bool, str | None]:
        """Resolve subject mapping following strict priority order."""
        raw_clean = normalize_whitespace(raw_subject_name)
        raw_norm = normalize_subject_key(raw_clean)

        # 1. Explicit user override
        if override is not None:
            if override.target_subject_id is not None:
                subj = self.subjects_by_id.get(override.target_subject_id)
                if subj is None or subj.grade_level != grade_level:
                    return (
                        None,
                        "unresolved",
                        False,
                        f"Override target_subject_id={override.target_subject_id} tidak valid untuk tingkat {grade_level}.",
                    )
                self._save_alias(grade_level, raw_norm, subj.id, persist=persist)
                return subj, "user_override", False, None

            if override.new_subject_name is not None:
                custom_display = normalize_whitespace(override.new_subject_name)
                custom_key = normalize_subject_key(custom_display)
                if not custom_key:
                    return None, "unresolved", False, "Nama mapel baru pada override tidak boleh kosong."
                existing = self.subjects_by_key.get((grade_level, custom_key))
                if existing is not None:
                    self._save_alias(grade_level, raw_norm, existing.id, persist=persist)
                    return existing, "user_override", False, None
                new_subj = self._create_subject(
                    grade_level, custom_key, custom_display, persist=persist, now=now
                )
                self._save_alias(grade_level, raw_norm, new_subj.id, persist=persist)
                return new_subj, "new_subject", True, None

        if not raw_norm:
            return None, "unresolved", False, "Nama mata pelajaran tidak terdeteksi; tentukan override di Preview."

        # 2. Saved alias in session
        alias_subj_id = self.aliases.get((grade_level, raw_norm))
        if alias_subj_id is not None and alias_subj_id in self.subjects_by_id:
            return self.subjects_by_id[alias_subj_id], "saved_alias", False, None

        # 3. Islam and Kristen use the same AGAMA column within each grade.
        if is_religion_subject(raw_norm):
            shared = self.subjects_by_key.get((grade_level, "AGAMA"))
            if shared is not None:
                self._save_alias(grade_level, raw_norm, shared.id, persist=persist)
                return shared, "exact" if raw_norm == "AGAMA" else "default_alias", False, None
            shared = self._create_subject(grade_level, "AGAMA", "AGAMA", persist=persist, now=now)
            self._save_alias(grade_level, raw_norm, shared.id, persist=persist)
            return shared, "new_subject", True, None

        # 4. Exact canonical_key match
        exact = self.subjects_by_key.get((grade_level, raw_norm))
        if exact is not None:
            self._save_alias(grade_level, raw_norm, exact.id, persist=persist)
            return exact, "exact", False, None

        # 5. Default alias dictionary match against existing subjects
        default_target = DEFAULT_SUBJECT_ALIASES.get(raw_norm)
        if default_target is not None:
            aliased = self.subjects_by_key.get((grade_level, default_target))
            if aliased is not None:
                self._save_alias(grade_level, raw_norm, aliased.id, persist=persist)
                return aliased, "default_alias", False, None

        # 6. Create new subject at end of grade's column order
        new_subj = self._create_subject(grade_level, raw_norm, raw_clean, persist=persist, now=now)
        self._save_alias(grade_level, raw_norm, new_subj.id, persist=persist)
        return new_subj, "new_subject", True, None

    def _create_subject(
        self,
        grade_level: str,
        canonical_key: str,
        display_name: str,
        *,
        persist: bool,
        now: str,
    ) -> _SubjectState:
        next_order = self.max_subject_order.get(grade_level, 0) + 1
        if persist:
            cur = self.conn.execute(
                """
                INSERT INTO subjects (
                    session_id, grade_level, canonical_key, display_name, sort_order, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (self.session_id, grade_level, canonical_key, display_name, next_order, now),
            )
            subj_id = int(cur.lastrowid)
        else:
            subj_id = self._temp_subject_id
            self._temp_subject_id -= 1

        subj = _SubjectState(
            id=subj_id,
            grade_level=grade_level,
            canonical_key=canonical_key,
            display_name=display_name,
            sort_order=next_order,
        )
        self._register_subject(subj)
        return subj

    def _save_alias(
        self, grade_level: str, raw_name_norm: str, subject_id: int, *, persist: bool
    ) -> None:
        if not raw_name_norm:
            return
        self.aliases[(grade_level, raw_name_norm)] = subject_id
        if persist and subject_id > 0:
            self.conn.execute(
                """
                INSERT INTO subject_aliases (session_id, grade_level, raw_name_norm, subject_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (session_id, grade_level, raw_name_norm) DO UPDATE SET
                    subject_id = excluded.subject_id
                """,
                (self.session_id, grade_level, raw_name_norm, subject_id),
            )

    def heal_student(
        self,
        stu: _StudentState,
        row: ParsedCbtStudentRow,
        *,
        persist: bool,
    ) -> tuple[CodeHealItem | None, bool, bool]:
        """Auto-heal corrupted participant_code and/or corrupted class_name.

        Returns:
            (heal_item_or_none, did_heal_code, did_heal_class)
        """
        old_code = stu.participant_code
        new_code = row.participant_code

        can_heal_code = (
            is_anomalous_participant_code(old_code)
            and bool(new_code)
            and not is_anomalous_participant_code(new_code)
        )
        if can_heal_code:
            occupant = self.students_by_code.get((stu.grade_level, new_code))
            if occupant is not None and occupant.id != stu.id:
                can_heal_code = False

        can_heal_class = (
            is_anomalous_class_name(stu.class_name)
            and bool(row.class_name)
            and not is_anomalous_class_name(row.class_name)
        )

        if not can_heal_code and not can_heal_class:
            return None, False, False

        old_class_logged: str | None = None
        new_class_logged: str | None = None

        if can_heal_code:
            self.students_by_code.pop((stu.grade_level, old_code), None)
            stu.participant_code = new_code
            self.students_by_code[(stu.grade_level, new_code)] = stu

        if can_heal_class:
            old_class_logged = stu.class_label_raw
            new_class_logged = row.class_label_raw
            stu.class_label_raw = row.class_label_raw
            stu.class_name = row.class_name
            stu.exam_shift = row.exam_shift

        if persist and stu.id > 0:
            self.conn.execute(
                """
                UPDATE students
                SET participant_code = ?, class_label_raw = ?, class_name = ?, exam_shift = ?
                WHERE id = ?
                """,
                (stu.participant_code, stu.class_label_raw, stu.class_name, stu.exam_shift, stu.id),
            )

        return (
            CodeHealItem(
                student_id=stu.id,
                full_name=stu.full_name,
                old_code=old_code,
                new_code=stu.participant_code,
                old_class=old_class_logged,
                new_class=new_class_logged,
            ),
            can_heal_code,
            can_heal_class,
        )

    def create_student(
        self,
        grade_level: str,
        row: ParsedCbtStudentRow,
        *,
        persist: bool,
        now: str,
    ) -> _StudentState:
        next_order = self.max_student_order.get(grade_level, 0) + 1
        code = row.participant_code or f"TMP-{grade_level}-{next_order}"
        if persist:
            cur = self.conn.execute(
                """
                INSERT INTO students (
                    session_id, grade_level, participant_code, full_name, full_name_norm,
                    class_label_raw, class_name, exam_shift, sort_order, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.session_id,
                    grade_level,
                    code,
                    row.full_name,
                    row.full_name_norm,
                    row.class_label_raw,
                    row.class_name,
                    row.exam_shift,
                    next_order,
                    now,
                ),
            )
            stu_id = int(cur.lastrowid)
        else:
            stu_id = self._temp_student_id
            self._temp_student_id -= 1

        stu = _StudentState(
            id=stu_id,
            grade_level=grade_level,
            participant_code=code,
            full_name=row.full_name,
            full_name_norm=row.full_name_norm,
            class_label_raw=row.class_label_raw,
            class_name=row.class_name,
            exam_shift=row.exam_shift,
            sort_order=next_order,
        )
        self._register_student(stu)
        return stu

    def upsert_score(
        self,
        student_id: int,
        subject_id: int,
        status: Literal["SCORED", "TU"],
        score_real: Decimal | None,
        *,
        persist: bool,
        batch_id: int | None,
        now: str,
    ) -> None:
        self.scores[(student_id, subject_id)] = _ScoreState(
            status=status,
            score_real=score_real,
            source_type="CBT_XLS",
        )
        if persist and student_id > 0 and subject_id > 0:
            score_str = decimal_to_clean_str(score_real) if status == "SCORED" and score_real is not None else None
            self.conn.execute(
                """
                INSERT INTO scores (
                    session_id, student_id, subject_id, status, score_real,
                    source_type, last_batch_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'CBT_XLS', ?, ?)
                ON CONFLICT (student_id, subject_id) DO UPDATE SET
                    status        = excluded.status,
                    score_real    = excluded.score_real,
                    source_type   = 'CBT_XLS',
                    last_batch_id = excluded.last_batch_id,
                    updated_at    = excluded.updated_at
                """,
                (self.session_id, student_id, subject_id, status, score_str, batch_id, now),
            )


def _sort_files_deterministically(
    files: list[ParsedCbtFile],
) -> list[tuple[int, ParsedCbtFile]]:
    """Order files chronologically by CBT export timestamp, then original upload index."""
    indexed = list(enumerate(files))
    indexed.sort(
        key=lambda item: (
            item[1].cbt_exported_at is None,
            item[1].cbt_exported_at or "",
            item[0],
        )
    )
    return indexed


def _execute_merge_plan(
    conn: sqlite3.Connection,
    session_id: int,
    files: list[ParsedCbtFile],
    *,
    overrides: dict[int, MergeFileOverride] | None,
    options: MergeOptions,
    persist: bool,
) -> MergeBatchResult:
    session_row = conn.execute(
        "SELECT id FROM exam_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    if session_row is None:
        raise ValueError(f"Sesi ujian #{session_id} tidak ditemukan.")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    workspace = _SessionWorkspace(conn, session_id)
    ordered_files = _sort_files_deterministically(files)
    overrides_map = overrides or {}

    snapshot_id: int | None = None
    batch_id: int | None = None

    if persist:
        file_label = (
            ordered_files[0][1].filename
            if len(ordered_files) == 1
            else f"{len(ordered_files)} file CBT"
        )
        snapshot_id = create_snapshot(
            conn,
            session_id,
            f"Sebelum merge {file_label}",
            commit=False,
        )
        cur = conn.execute(
            """
            INSERT INTO import_batches (
                session_id, batch_type, snapshot_id, file_count, created_at
            ) VALUES (?, 'CBT_XLS', ?, ?, ?)
            """,
            (session_id, snapshot_id, len(ordered_files), now),
        )
        batch_id = int(cur.lastrowid)

    batch_result = MergeBatchResult(
        session_id=session_id,
        is_dry_run=not persist,
        can_commit=True,
        batch_id=batch_id,
        snapshot_id=snapshot_id,
        total_files=len(ordered_files),
    )

    for input_idx, parsed in ordered_files:
        override = overrides_map.get(input_idx)
        grade = (
            override.grade_level.upper()
            if override is not None and override.grade_level
            else parsed.detected_grade
        )

        report = FileMergeReport(
            input_index=input_idx,
            filename=parsed.filename,
            grade_level=grade,
            detected_subject=parsed.detected_subject,
            mapped_subject_id=None,
            mapped_subject_name="",
            mapped_subject_key="",
            subject_match_source="unresolved",
            is_new_subject=False,
            cbt_exported_at=parsed.cbt_exported_at,
            total_rows=parsed.total_rows,
            warnings=list(parsed.warnings),
        )

        if grade not in VALID_GRADES:
            msg = f"Tingkat kelas tidak valid atau tidak terdeteksi untuk '{parsed.filename}'."
            report.errors.append(msg)
            report.can_commit = False
            batch_result.can_commit = False
            batch_result.file_reports.append(report)
            if persist:
                raise ValueError(msg)
            continue

        subj, match_source, is_new_subj, subj_err = workspace.resolve_or_create_subject(
            grade,
            parsed.detected_subject,
            override,
            persist=persist,
            now=now,
        )
        if subj is None or subj_err:
            msg = subj_err or f"Mapel tidak dapat dipetakan untuk '{parsed.filename}'."
            report.errors.append(msg)
            report.can_commit = False
            batch_result.can_commit = False
            batch_result.file_reports.append(report)
            if persist:
                raise ValueError(msg)
            continue

        report.mapped_subject_id = subj.id if subj.id > 0 else None
        report.mapped_subject_name = subj.display_name
        report.mapped_subject_key = subj.canonical_key
        report.subject_match_source = match_source
        report.is_new_subject = is_new_subj

        for row in parsed.rows:
            # 1. Student matching
            matched_student: _StudentState | None = None
            if row.participant_code:
                matched_student = workspace.students_by_code.get((grade, row.participant_code))
                if matched_student is not None:
                    report.matched_by_code += 1
                    if options.auto_heal_codes:
                        healed, did_code, did_class = workspace.heal_student(
                            matched_student, row, persist=persist
                        )
                        if healed is not None:
                            if did_code:
                                report.code_heal_count += 1
                            if did_class:
                                report.class_heal_count += 1
                            report.code_heals.append(healed)

            if matched_student is None:
                candidates = workspace.students_by_name.get((grade, row.full_name_norm), [])
                if len(candidates) == 1:
                    cand = candidates[0]
                    # Do NOT collapse two distinct students who both have clean numeric participant_codes
                    # (e.g. two different students sharing the exact same full name like 'ACHMAD FAUZAN').
                    both_clean_distinct = (
                        bool(row.participant_code)
                        and bool(cand.participant_code)
                        and not is_anomalous_participant_code(row.participant_code)
                        and not is_anomalous_participant_code(cand.participant_code)
                        and row.participant_code != cand.participant_code
                    )
                    if not both_clean_distinct:
                        matched_student = cand
                        report.matched_by_name += 1
                        if options.auto_heal_codes:
                            healed, did_code, did_class = workspace.heal_student(
                                matched_student, row, persist=persist
                            )
                            if healed is not None:
                                if did_code:
                                    report.code_heal_count += 1
                                if did_class:
                                    report.class_heal_count += 1
                                report.code_heals.append(healed)
                elif len(candidates) > 1:
                    report.ambiguous_count += 1
                    report.unmatched_count += 1
                    report.ambiguous_rows.append(
                        AmbiguousRowItem(
                            row_number=row.row_number,
                            participant_code=row.participant_code,
                            full_name=row.full_name,
                            class_name=row.class_name,
                            candidate_codes=[c.participant_code for c in candidates],
                        )
                    )
                    continue

                if matched_student is None:
                    # Brand new student not in session roster
                    report.new_students_count += 1
                    report.new_students.append(
                        NewStudentItem(
                            row_number=row.row_number,
                            participant_code=row.participant_code,
                            full_name=row.full_name,
                            class_label_raw=row.class_label_raw,
                            class_name=row.class_name,
                            status=row.status,
                            score_real=(
                                decimal_to_clean_str(row.score_real)
                                if row.score_real is not None
                                else None
                            ),
                        )
                    )
                    if not options.add_new_students:
                        report.unmatched_count += 1
                        continue
                    matched_student = workspace.create_student(
                        grade, row, persist=persist, now=now
                    )

            report.matched_count += 1

            # 2. Smart Merge score rules (3-state)
            existing_score = workspace.scores.get((matched_student.id, subj.id))

            if row.status == "SCORED" and row.score_real is not None:
                if existing_score is None:
                    workspace.upsert_score(
                        matched_student.id,
                        subj.id,
                        "SCORED",
                        row.score_real,
                        persist=persist,
                        batch_id=batch_id,
                        now=now,
                    )
                    report.new_scored += 1
                elif existing_score.status == "TU":
                    workspace.upsert_score(
                        matched_student.id,
                        subj.id,
                        "SCORED",
                        row.score_real,
                        persist=persist,
                        batch_id=batch_id,
                        now=now,
                    )
                    report.updated_followup += 1
                else:
                    # Existing SCORED
                    if existing_score.source_type == "MANUAL" and not options.overwrite_manual:
                        report.preserved_manual += 1
                    elif (
                        existing_score.score_real != row.score_real
                        or existing_score.source_type == "MASTER_IMPORT"
                    ):
                        workspace.upsert_score(
                            matched_student.id,
                            subj.id,
                            "SCORED",
                            row.score_real,
                            persist=persist,
                            batch_id=batch_id,
                            now=now,
                        )
                        report.updated_score += 1
                    else:
                        report.unchanged += 1
            else:
                # Incoming row has blank score -> TU
                if existing_score is None:
                    workspace.upsert_score(
                        matched_student.id,
                        subj.id,
                        "TU",
                        None,
                        persist=persist,
                        batch_id=batch_id,
                        now=now,
                    )
                    report.new_tu += 1
                elif existing_score.status == "TU":
                    report.unchanged += 1
                else:
                    # Existing SCORED -> NEVER overwrite with TU!
                    report.preserved_count += 1

        if persist and batch_id is not None:
            conn.execute(
                """
                INSERT INTO import_batch_files (
                    batch_id, filename, detected_grade, detected_subject,
                    mapped_subject_id, cbt_exported_at, summary_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    parsed.filename,
                    grade,
                    parsed.detected_subject,
                    subj.id if subj.id > 0 else None,
                    parsed.cbt_exported_at,
                    json.dumps(report.to_summary_dict(), ensure_ascii=False),
                ),
            )

        batch_result.file_reports.append(report)
        batch_result.total_matched += report.matched_count
        batch_result.total_new_scored += report.new_scored
        batch_result.total_updated_followup += report.updated_followup
        batch_result.total_updated_score += report.updated_score
        batch_result.total_preserved += report.preserved_count
        batch_result.total_preserved_manual += report.preserved_manual
        batch_result.total_new_tu += report.new_tu
        batch_result.total_unchanged += report.unchanged
        batch_result.total_new_students += report.new_students_count
        batch_result.total_code_heals += report.code_heal_count
        batch_result.total_ambiguous += report.ambiguous_count
        batch_result.total_unmatched += report.unmatched_count

    if persist and batch_id is not None:
        conn.execute(
            """
            UPDATE import_batches
            SET matched_count = ?, updated_followup = ?, preserved_count = ?,
                new_tu_count = ?, unmatched_count = ?
            WHERE id = ?
            """,
            (
                batch_result.total_matched,
                batch_result.total_updated_followup,
                batch_result.total_preserved + batch_result.total_preserved_manual,
                batch_result.total_new_tu,
                batch_result.total_unmatched,
                batch_id,
            ),
        )
        conn.execute(
            "UPDATE exam_sessions SET updated_at = ? WHERE id = ?",
            (now, session_id),
        )

    return batch_result


def preview_merge(
    conn: sqlite3.Connection,
    session_id: int,
    files: list[ParsedCbtFile],
    *,
    overrides: dict[int, MergeFileOverride] | None = None,
    options: MergeOptions | None = None,
) -> MergeBatchResult:
    """Run a 100% read-only dry-run simulation of merging one or more CBT `.xls` files."""
    if not files:
        raise ValueError("Minimal 1 file CBT diperlukan untuk preview merge.")
    return _execute_merge_plan(
        conn,
        session_id,
        files,
        overrides=overrides,
        options=options or MergeOptions(),
        persist=False,
    )


def commit_merge(
    conn: sqlite3.Connection,
    session_id: int,
    files: list[ParsedCbtFile],
    *,
    overrides: dict[int, MergeFileOverride] | None = None,
    options: MergeOptions | None = None,
) -> MergeBatchResult:
    """Atomically create an Undo snapshot, execute smart merge, and save full audit log."""
    if not files:
        raise ValueError("Minimal 1 file CBT diperlukan untuk commit merge.")
    with transaction(conn):
        return _execute_merge_plan(
            conn,
            session_id,
            files,
            overrides=overrides,
            options=options or MergeOptions(),
            persist=True,
        )
