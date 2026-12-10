"""Pure-Decimal non-destructive score conversion engine (ROUND_HALF_UP)."""

from __future__ import annotations

import sqlite3
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from app.db.connection import transaction
from app.services.normalization import VALID_GRADES, decimal_to_clean_str, parse_decimal_value

RuleScope = Literal["GLOBAL", "GRADE", "SUBJECT", "DEFAULT"]
ConversionMode = Literal["REAL", "CLAMP", "LINEAR"]


@dataclass(slots=True)
class ConversionRule:
    id: int | None
    session_id: int
    scope: RuleScope
    grade_level: str | None
    subject_id: int | None
    mode: ConversionMode
    min_target: Decimal | None = None
    max_target: Decimal | None = None
    min_real_override: Decimal | None = None
    max_real_override: Decimal | None = None
    decimal_places: int = 0
    zero_as_tu: bool = False
    updated_at: str | None = None


@dataclass(slots=True)
class ScoreInput:
    student_id: int
    status: Literal["SCORED", "TU"]
    score_real: Decimal | None
    source_type: Literal["CBT_XLS", "MASTER_IMPORT", "MANUAL"] = "CBT_XLS"


@dataclass(slots=True)
class ConvertedScore:
    student_id: int
    display_value: str  # e.g. "83", "83.5", "TU"
    numeric_value: Decimal | None  # None when TU
    is_tu: bool
    is_bypassed: bool
    is_zero_as_tu: bool
    raw_score: Decimal | None
    source_type: str


@dataclass(slots=True)
class SubjectConversionResult:
    effective_rule: ConversionRule
    scores_by_student: dict[int, ConvertedScore]
    total_entries: int
    eligible_count: int
    tu_count: int
    zero_as_tu_count: int
    bypass_count: int
    actual_min_real: Decimal | None
    actual_max_real: Decimal | None
    effective_min_real: Decimal | None
    effective_max_real: Decimal | None
    min_converted: Decimal | None
    max_converted: Decimal | None


@dataclass(slots=True)
class ConversionPreviewSample:
    student_id: int
    participant_code: str
    full_name: str
    class_name: str
    source_type: str
    status_real: str
    score_real: str | None
    converted_display: str
    is_tu: bool
    is_bypassed: bool
    is_zero_as_tu: bool


@dataclass(slots=True)
class SubjectConversionPreview:
    subject_id: int
    grade_level: str
    subject_name: str
    effective_rule: ConversionRule
    total_entries: int
    eligible_count: int
    tu_count: int
    zero_as_tu_count: int
    bypass_count: int
    actual_min_real: str | None
    actual_max_real: str | None
    effective_min_real: str | None
    effective_max_real: str | None
    min_converted: str | None
    max_converted: str | None
    samples: list[ConversionPreviewSample] = field(default_factory=list)


def round_half_up(value: Decimal, decimal_places: int = 0) -> Decimal:
    """Round a Decimal using exact arithmetic ROUND_HALF_UP (never banker's rounding)."""
    if decimal_places < 0 or decimal_places > 2:
        raise ValueError("decimal_places harus di antara 0 sampai 2.")
    quant = Decimal("1") if decimal_places == 0 else Decimal("1").scaleb(-decimal_places)
    return value.quantize(quant, rounding=ROUND_HALF_UP)


def format_converted_decimal(value: Decimal, decimal_places: int) -> str:
    """Format a quantized Decimal according to `decimal_places` without scientific notation."""
    quantized = round_half_up(value, decimal_places)
    return format(quantized, "f")


def default_rule(session_id: int) -> ConversionRule:
    """Return the built-in fallback rule when no DB rule exists."""
    return ConversionRule(
        id=None,
        session_id=session_id,
        scope="DEFAULT",
        grade_level=None,
        subject_id=None,
        mode="REAL",
        min_target=None,
        max_target=None,
        min_real_override=None,
        max_real_override=None,
        decimal_places=0,
        zero_as_tu=False,
        updated_at=None,
    )


def _row_to_rule(row: sqlite3.Row) -> ConversionRule:
    return ConversionRule(
        id=int(row["id"]),
        session_id=int(row["session_id"]),
        scope=row["scope"],
        grade_level=row["grade_level"],
        subject_id=int(row["subject_id"]) if row["subject_id"] is not None else None,
        mode=row["mode"],
        min_target=Decimal(row["min_target"]) if row["min_target"] is not None else None,
        max_target=Decimal(row["max_target"]) if row["max_target"] is not None else None,
        min_real_override=(
            Decimal(row["min_real_override"]) if row["min_real_override"] is not None else None
        ),
        max_real_override=(
            Decimal(row["max_real_override"]) if row["max_real_override"] is not None else None
        ),
        decimal_places=int(row["decimal_places"]),
        zero_as_tu=bool(row["zero_as_tu"]),
        updated_at=row["updated_at"],
    )


def validate_rule_params(
    *,
    scope: str,
    grade_level: str | None,
    subject_id: int | None,
    mode: str,
    min_target: Decimal | None,
    max_target: Decimal | None,
    min_real_override: Decimal | None,
    max_real_override: Decimal | None,
    decimal_places: int,
) -> None:
    """Validate conversion rule parameters strictly before saving or applying."""
    if scope not in ("GLOBAL", "GRADE", "SUBJECT", "DEFAULT"):
        raise ValueError(f"Scope konversi tidak valid: {scope!r}")
    if scope == "GLOBAL" and (grade_level is not None or subject_id is not None):
        raise ValueError("Scope GLOBAL tidak boleh mengisi grade_level atau subject_id.")
    if scope == "GRADE":
        if grade_level not in VALID_GRADES:
            raise ValueError(f"Scope GRADE wajib memiliki grade_level valid ({VALID_GRADES}).")
        if subject_id is not None:
            raise ValueError("Scope GRADE tidak boleh mengisi subject_id.")
    if scope == "SUBJECT" and subject_id is None:
        raise ValueError("Scope SUBJECT wajib memiliki subject_id.")

    if mode not in ("REAL", "CLAMP", "LINEAR"):
        raise ValueError(f"Mode konversi tidak valid: {mode!r}")

    if not isinstance(decimal_places, int) or decimal_places < 0 or decimal_places > 2:
        raise ValueError("decimal_places harus berupa bilangan bulat 0, 1, atau 2.")

    if mode in ("CLAMP", "LINEAR"):
        if min_target is None or max_target is None:
            raise ValueError(f"Mode {mode} wajib mengisi min_target dan max_target.")
        if min_target > max_target:
            raise ValueError("min_target tidak boleh lebih besar dari max_target.")

    if (
        min_real_override is not None
        and max_real_override is not None
        and min_real_override > max_real_override
    ):
        raise ValueError("min_real_override tidak boleh lebih besar dari max_real_override.")


def upsert_conversion_rule(
    conn: sqlite3.Connection,
    session_id: int,
    *,
    scope: Literal["GLOBAL", "GRADE", "SUBJECT"],
    mode: ConversionMode,
    grade_level: str | None = None,
    subject_id: int | None = None,
    min_target: Decimal | str | int | None = None,
    max_target: Decimal | str | int | None = None,
    min_real_override: Decimal | str | int | None = None,
    max_real_override: Decimal | str | int | None = None,
    decimal_places: int = 0,
    zero_as_tu: bool = False,
    _manage_transaction: bool = True,
) -> ConversionRule:
    """Create or update a conversion rule for GLOBAL, GRADE, or SUBJECT scope."""
    dec_min_target = parse_decimal_value(min_target)
    dec_max_target = parse_decimal_value(max_target)
    dec_min_real = parse_decimal_value(min_real_override)
    dec_max_real = parse_decimal_value(max_real_override)

    # For SUBJECT scope, normalize grade_level from the subject row if not supplied
    if scope == "SUBJECT" and subject_id is not None:
        subj_row = conn.execute(
            "SELECT grade_level FROM subjects WHERE id = ? AND session_id = ?",
            (subject_id, session_id),
        ).fetchone()
        if subj_row is None:
            raise ValueError(f"Subject #{subject_id} tidak ditemukan di sesi #{session_id}.")
        grade_level = str(subj_row["grade_level"])

    validate_rule_params(
        scope=scope,
        grade_level=grade_level,
        subject_id=subject_id,
        mode=mode,
        min_target=dec_min_target,
        max_target=dec_max_target,
        min_real_override=dec_min_real,
        max_real_override=dec_max_real,
        decimal_places=decimal_places,
    )

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    s_min_t = decimal_to_clean_str(dec_min_target) if dec_min_target is not None else None
    s_max_t = decimal_to_clean_str(dec_max_target) if dec_max_target is not None else None
    s_min_r = decimal_to_clean_str(dec_min_real) if dec_min_real is not None else None
    s_max_r = decimal_to_clean_str(dec_max_real) if dec_max_real is not None else None
    z_flag = 1 if zero_as_tu else 0

    with transaction(conn) if _manage_transaction else nullcontext(conn):
        if scope == "GLOBAL":
            existing = conn.execute(
                "SELECT id FROM conversion_rules WHERE session_id = ? AND scope = 'GLOBAL'",
                (session_id,),
            ).fetchone()
        elif scope == "GRADE":
            existing = conn.execute(
                "SELECT id FROM conversion_rules WHERE session_id = ? AND scope = 'GRADE' AND grade_level = ?",
                (session_id, grade_level),
            ).fetchone()
        else:
            existing = conn.execute(
                "SELECT id FROM conversion_rules WHERE session_id = ? AND scope = 'SUBJECT' AND subject_id = ?",
                (session_id, subject_id),
            ).fetchone()

        if existing is not None:
            rule_id = int(existing["id"])
            conn.execute(
                """
                UPDATE conversion_rules
                SET mode = ?, min_target = ?, max_target = ?,
                    min_real_override = ?, max_real_override = ?,
                    decimal_places = ?, zero_as_tu = ?, updated_at = ?
                WHERE id = ?
                """,
                (mode, s_min_t, s_max_t, s_min_r, s_max_r, decimal_places, z_flag, now, rule_id),
            )
        else:
            cur = conn.execute(
                """
                INSERT INTO conversion_rules (
                    session_id, scope, grade_level, subject_id, mode,
                    min_target, max_target, min_real_override, max_real_override,
                    decimal_places, zero_as_tu, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    scope,
                    grade_level,
                    subject_id,
                    mode,
                    s_min_t,
                    s_max_t,
                    s_min_r,
                    s_max_r,
                    decimal_places,
                    z_flag,
                    now,
                ),
            )
            rule_id = int(cur.lastrowid)

    row = conn.execute("SELECT * FROM conversion_rules WHERE id = ?", (rule_id,)).fetchone()
    return _row_to_rule(row)


def upsert_grade_rules_bulk(
    conn: sqlite3.Connection,
    session_id: int,
    *,
    mode: ConversionMode,
    targets: dict[str, tuple[str | None, str | None]],
    zero_as_tu_by_grade: dict[str, bool] | None = None,
    min_real_override: str | None = None,
    max_real_override: str | None = None,
    decimal_places: int = 0,
    zero_as_tu: bool = False,
) -> list[ConversionRule]:
    """Save one shared mode with independent bounds for X, XI, XII atomically."""
    if set(targets) != set(VALID_GRADES):
        raise ValueError("Aturan semua kelas harus memuat KELAS X, XI, dan XII tepat satu kali.")
    if zero_as_tu_by_grade and not set(zero_as_tu_by_grade).issubset(VALID_GRADES):
        raise ValueError("Pengaturan TU hanya boleh untuk KELAS X, XI, dan XII.")

    real_min = parse_decimal_value(min_real_override)
    real_max = parse_decimal_value(max_real_override)
    parsed_targets = {}
    for grade in VALID_GRADES:
        target_min, target_max = targets[grade]
        parsed_min = parse_decimal_value(target_min)
        parsed_max = parse_decimal_value(target_max)
        validate_rule_params(
            scope="GRADE",
            grade_level=grade,
            subject_id=None,
            mode=mode,
            min_target=parsed_min,
            max_target=parsed_max,
            min_real_override=real_min,
            max_real_override=real_max,
            decimal_places=decimal_places,
        )
        parsed_targets[grade] = (parsed_min, parsed_max)

    saved = []
    with transaction(conn):
        for grade in VALID_GRADES:
            target_min, target_max = parsed_targets[grade]
            saved.append(
                upsert_conversion_rule(
                    conn,
                    session_id,
                    scope="GRADE",
                    grade_level=grade,
                    mode=mode,
                    min_target=target_min,
                    max_target=target_max,
                    min_real_override=real_min,
                    max_real_override=real_max,
                    decimal_places=decimal_places,
                    zero_as_tu=(zero_as_tu_by_grade or {}).get(grade, zero_as_tu),
                    _manage_transaction=False,
                )
            )
    return saved


def delete_conversion_rule(conn: sqlite3.Connection, session_id: int, rule_id: int) -> bool:
    """Delete a conversion rule by ID within a session."""
    with transaction(conn):
        cur = conn.execute(
            "DELETE FROM conversion_rules WHERE id = ? AND session_id = ?",
            (rule_id, session_id),
        )
        return cur.rowcount > 0


def list_conversion_rules(conn: sqlite3.Connection, session_id: int) -> list[ConversionRule]:
    """Return all configured conversion rules for a session."""
    rows = conn.execute(
        """
        SELECT * FROM conversion_rules
        WHERE session_id = ?
        ORDER BY
            CASE scope WHEN 'GLOBAL' THEN 1 WHEN 'GRADE' THEN 2 ELSE 3 END,
            grade_level,
            subject_id
        """,
        (session_id,),
    ).fetchall()
    return [_row_to_rule(r) for r in rows]


def resolve_effective_rule(
    conn: sqlite3.Connection,
    session_id: int,
    grade_level: str,
    subject_id: int,
    *,
    rules_cache: list[ConversionRule] | None = None,
) -> ConversionRule:
    """Resolve the active conversion rule with strict hierarchy: SUBJECT > GRADE > GLOBAL > DEFAULT."""
    rules = rules_cache if rules_cache is not None else list_conversion_rules(conn, session_id)

    grade_rule: ConversionRule | None = None
    global_rule: ConversionRule | None = None

    for rule in rules:
        if rule.scope == "SUBJECT" and rule.subject_id == subject_id:
            return rule
        if rule.scope == "GRADE" and rule.grade_level == grade_level:
            grade_rule = rule
        elif rule.scope == "GLOBAL":
            global_rule = rule

    if grade_rule is not None:
        return grade_rule
    if global_rule is not None:
        return global_rule
    return default_rule(session_id)


def convert_subject_scores(
    entries: list[ScoreInput],
    rule: ConversionRule,
) -> SubjectConversionResult:
    """Apply a conversion rule to all score entries of a single subject in pure Decimal.

    Evaluation order:
    1. Absent student entries are simply not present (blank cell in Excel).
    2. `status == 'TU'` -> `'TU'`.
    3. `source_type == 'MASTER_IMPORT'` -> BYPASS conversion and EXCLUDE from linear min/max.
    4. `rule.zero_as_tu and score_real == 0` -> `'TU'` and EXCLUDE from linear min/max.
    5. Apply `REAL`, `CLAMP`, or `LINEAR` in pure `Decimal` with `ROUND_HALF_UP`.
    """
    validate_rule_params(
        scope=rule.scope,
        grade_level=rule.grade_level,
        subject_id=rule.subject_id,
        mode=rule.mode,
        min_target=rule.min_target,
        max_target=rule.max_target,
        min_real_override=rule.min_real_override,
        max_real_override=rule.max_real_override,
        decimal_places=rule.decimal_places,
    )

    # Pass 1: collect eligible real scores (exclude TU, MASTER_IMPORT, and zero_as_tu)
    eligible_reals: list[Decimal] = []
    for entry in entries:
        if entry.status != "SCORED" or entry.score_real is None:
            continue
        if entry.source_type == "MASTER_IMPORT":
            continue
        if rule.zero_as_tu and entry.score_real == Decimal("0"):
            continue
        eligible_reals.append(entry.score_real)

    actual_min_real = min(eligible_reals) if eligible_reals else None
    actual_max_real = max(eligible_reals) if eligible_reals else None

    effective_min_real = (
        rule.min_real_override if rule.min_real_override is not None else actual_min_real
    )
    effective_max_real = (
        rule.max_real_override if rule.max_real_override is not None else actual_max_real
    )

    # Pass 2: convert each entry
    scores_by_student: dict[int, ConvertedScore] = {}
    tu_count = 0
    zero_as_tu_count = 0
    bypass_count = 0
    converted_nums: list[Decimal] = []

    for entry in entries:
        # 2. Explicit TU
        if entry.status == "TU" or entry.score_real is None:
            tu_count += 1
            scores_by_student[entry.student_id] = ConvertedScore(
                student_id=entry.student_id,
                display_value="TU",
                numeric_value=None,
                is_tu=True,
                is_bypassed=False,
                is_zero_as_tu=False,
                raw_score=None,
                source_type=entry.source_type,
            )
            continue

        # 3. Bypass MASTER_IMPORT (already converted in imported master file)
        if entry.source_type == "MASTER_IMPORT":
            bypass_count += 1
            scores_by_student[entry.student_id] = ConvertedScore(
                student_id=entry.student_id,
                display_value=decimal_to_clean_str(entry.score_real),
                numeric_value=entry.score_real,
                is_tu=False,
                is_bypassed=True,
                is_zero_as_tu=False,
                raw_score=entry.score_real,
                source_type=entry.source_type,
            )
            continue

        # 4. zero_as_tu evaluation
        if rule.zero_as_tu and entry.score_real == Decimal("0"):
            tu_count += 1
            zero_as_tu_count += 1
            scores_by_student[entry.student_id] = ConvertedScore(
                student_id=entry.student_id,
                display_value="TU",
                numeric_value=None,
                is_tu=True,
                is_bypassed=False,
                is_zero_as_tu=True,
                raw_score=entry.score_real,
                source_type=entry.source_type,
            )
            continue

        # 5. Pure Decimal conversion
        score_real = entry.score_real
        if rule.mode == "REAL":
            raw_conv = score_real
        elif rule.mode == "CLAMP":
            assert rule.min_target is not None and rule.max_target is not None
            raw_conv = max(rule.min_target, min(rule.max_target, score_real))
        else:  # LINEAR
            assert rule.min_target is not None and rule.max_target is not None
            assert effective_min_real is not None and effective_max_real is not None
            if effective_min_real == effective_max_real:
                raw_conv = rule.min_target if score_real == Decimal("0") else rule.max_target
            elif effective_min_real > effective_max_real:
                raw_conv = rule.min_target if score_real <= effective_min_real else rule.max_target
            else:
                span_real = effective_max_real - effective_min_real
                span_target = rule.max_target - rule.min_target
                raw_conv = rule.min_target + ((score_real - effective_min_real) * span_target) / span_real
                raw_conv = max(rule.min_target, min(rule.max_target, raw_conv))

        final_dec = round_half_up(raw_conv, rule.decimal_places)
        converted_nums.append(final_dec)
        scores_by_student[entry.student_id] = ConvertedScore(
            student_id=entry.student_id,
            display_value=format(final_dec, "f"),
            numeric_value=final_dec,
            is_tu=False,
            is_bypassed=False,
            is_zero_as_tu=False,
            raw_score=score_real,
            source_type=entry.source_type,
        )

    return SubjectConversionResult(
        effective_rule=rule,
        scores_by_student=scores_by_student,
        total_entries=len(entries),
        eligible_count=len(eligible_reals),
        tu_count=tu_count,
        zero_as_tu_count=zero_as_tu_count,
        bypass_count=bypass_count,
        actual_min_real=actual_min_real,
        actual_max_real=actual_max_real,
        effective_min_real=effective_min_real,
        effective_max_real=effective_max_real,
        min_converted=min(converted_nums) if converted_nums else None,
        max_converted=max(converted_nums) if converted_nums else None,
    )


def preview_subject_conversion(
    conn: sqlite3.Connection,
    session_id: int,
    subject_id: int,
    *,
    rule_override: ConversionRule | None = None,
    sample_limit: int = 12,
) -> SubjectConversionPreview:
    """Compute live conversion statistics and representative student samples for UI preview."""
    subj = conn.execute(
        "SELECT id, grade_level, display_name FROM subjects WHERE id = ? AND session_id = ?",
        (subject_id, session_id),
    ).fetchone()
    if subj is None:
        raise ValueError(f"Subject #{subject_id} tidak ditemukan di sesi #{session_id}.")

    grade_level = str(subj["grade_level"])
    rule = (
        rule_override
        if rule_override is not None
        else resolve_effective_rule(conn, session_id, grade_level, subject_id)
    )

    rows = conn.execute(
        """
        SELECT sc.student_id, sc.status, sc.score_real, sc.source_type,
               st.participant_code, st.full_name, st.class_name
        FROM scores sc
        JOIN students st ON st.id = sc.student_id
        WHERE sc.session_id = ? AND sc.subject_id = ?
        ORDER BY st.sort_order, st.id
        """,
        (session_id, subject_id),
    ).fetchall()

    entries = [
        ScoreInput(
            student_id=int(r["student_id"]),
            status=r["status"],
            score_real=Decimal(r["score_real"]) if r["score_real"] is not None else None,
            source_type=r["source_type"],
        )
        for r in rows
    ]
    res = convert_subject_scores(entries, rule)

    # Pick representative samples across score spectrum (lowest, highest, spread, plus TU/zero/bypass)
    scored_rows = [
        r for r in rows if r["status"] == "SCORED" and r["score_real"] is not None
    ]
    scored_rows.sort(key=lambda r: Decimal(r["score_real"]))
    tu_rows = [r for r in rows if r["status"] == "TU"]

    chosen_ids: list[int] = []
    seen_ids: set[int] = set()

    def _pick(r: sqlite3.Row) -> None:
        sid = int(r["student_id"])
        if sid not in seen_ids and len(chosen_ids) < sample_limit:
            seen_ids.add(sid)
            chosen_ids.append(sid)

    if scored_rows:
        # Always include lowest and highest scored rows, then evenly spaced intermediates
        _pick(scored_rows[0])
        _pick(scored_rows[-1])
        target_scored = max(1, sample_limit - min(2, len(tu_rows)))
        if len(scored_rows) > 2 and target_scored > 2:
            step = (len(scored_rows) - 1) / (target_scored - 1)
            for idx in range(1, target_scored - 1):
                _pick(scored_rows[round(idx * step)])
    for r in tu_rows[:2]:
        _pick(r)

    row_by_student = {int(r["student_id"]): r for r in rows}
    samples: list[ConversionPreviewSample] = []
    for sid in chosen_ids:
        r = row_by_student[sid]
        conv = res.scores_by_student[sid]
        samples.append(
            ConversionPreviewSample(
                student_id=sid,
                participant_code=str(r["participant_code"]),
                full_name=str(r["full_name"]),
                class_name=str(r["class_name"]),
                source_type=str(r["source_type"]),
                status_real=str(r["status"]),
                score_real=str(r["score_real"]) if r["score_real"] is not None else None,
                converted_display=conv.display_value,
                is_tu=conv.is_tu,
                is_bypassed=conv.is_bypassed,
                is_zero_as_tu=conv.is_zero_as_tu,
            )
        )

    return SubjectConversionPreview(
        subject_id=subject_id,
        grade_level=grade_level,
        subject_name=str(subj["display_name"]),
        effective_rule=rule,
        total_entries=res.total_entries,
        eligible_count=res.eligible_count,
        tu_count=res.tu_count,
        zero_as_tu_count=res.zero_as_tu_count,
        bypass_count=res.bypass_count,
        actual_min_real=(
            decimal_to_clean_str(res.actual_min_real) if res.actual_min_real is not None else None
        ),
        actual_max_real=(
            decimal_to_clean_str(res.actual_max_real) if res.actual_max_real is not None else None
        ),
        effective_min_real=(
            decimal_to_clean_str(res.effective_min_real)
            if res.effective_min_real is not None
            else None
        ),
        effective_max_real=(
            decimal_to_clean_str(res.effective_max_real)
            if res.effective_max_real is not None
            else None
        ),
        min_converted=(
            format(res.min_converted, "f") if res.min_converted is not None else None
        ),
        max_converted=(
            format(res.max_converted, "f") if res.max_converted is not None else None
        ),
        samples=samples,
    )
