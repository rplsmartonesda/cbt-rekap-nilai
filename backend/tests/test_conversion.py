"""Unit tests for the pure-Decimal Conversion Engine (ROUND_HALF_UP)."""

from __future__ import annotations

import sqlite3
from decimal import Decimal

import pytest

from app.services.conversion import (
    ConversionRule,
    ScoreInput,
    convert_subject_scores,
    delete_conversion_rule,
    preview_subject_conversion,
    resolve_effective_rule,
    round_half_up,
    upsert_conversion_rule,
    upsert_grade_rules_bulk,
)


def _create_session_and_subjects(conn: sqlite3.Connection) -> tuple[int, dict[str, int]]:
    now = "2026-12-09T12:00:00+00:00"
    session_id = int(
        conn.execute(
            "INSERT INTO exam_sessions (name, academic_year, semester, is_active, created_at, updated_at) "
            "VALUES ('PAS Conv', '2026/2027', 'Ganjil', 1, ?, ?)",
            (now, now),
        ).lastrowid
    )
    subjects: dict[str, int] = {}
    for grade, key in (("X", "INDONESIA"), ("X", "MATEMATIKA"), ("XI", "PKK")):
        sid = int(
            conn.execute(
                "INSERT INTO subjects (session_id, grade_level, canonical_key, display_name, sort_order, created_at) "
                "VALUES (?, ?, ?, ?, 1, ?)",
                (session_id, grade, key, key, now),
            ).lastrowid
        )
        subjects[f"{grade}:{key}"] = sid
    conn.commit()
    return session_id, subjects


def test_round_half_up_never_uses_bankers_rounding() -> None:
    # Python round(82.5) == 82 (banker's rounding), ROUND_HALF_UP MUST give 83!
    assert round_half_up(Decimal("82.5"), 0) == Decimal("83")
    assert round_half_up(Decimal("83.5"), 0) == Decimal("84")
    assert round_half_up(Decimal("82.4"), 0) == Decimal("82")
    assert round_half_up(Decimal("82.45"), 1) == Decimal("82.5")
    assert round_half_up(Decimal("82.35"), 1) == Decimal("82.4")
    assert round_half_up(Decimal("82.445"), 2) == Decimal("82.45")


def test_real_and_clamp_modes() -> None:
    entries = [
        ScoreInput(1, "SCORED", Decimal("45.5"), "CBT_XLS"),
        ScoreInput(2, "SCORED", Decimal("82.5"), "CBT_XLS"),
        ScoreInput(3, "SCORED", Decimal("98.5"), "CBT_XLS"),
        ScoreInput(4, "TU", None, "CBT_XLS"),
    ]

    real_rule = ConversionRule(
        id=None, session_id=1, scope="GLOBAL", grade_level=None, subject_id=None,
        mode="REAL", decimal_places=0, zero_as_tu=False,
    )
    res_real = convert_subject_scores(entries, real_rule)
    assert res_real.scores_by_student[1].display_value == "46"
    assert res_real.scores_by_student[2].display_value == "83"
    assert res_real.scores_by_student[3].display_value == "99"
    assert res_real.scores_by_student[4].display_value == "TU"
    assert res_real.tu_count == 1

    clamp_rule = ConversionRule(
        id=None, session_id=1, scope="GLOBAL", grade_level=None, subject_id=None,
        mode="CLAMP", min_target=Decimal("75"), max_target=Decimal("90"),
        decimal_places=1, zero_as_tu=False,
    )
    res_clamp = convert_subject_scores(entries, clamp_rule)
    assert res_clamp.scores_by_student[1].display_value == "75.0"
    assert res_clamp.scores_by_student[2].display_value == "82.5"
    assert res_clamp.scores_by_student[3].display_value == "90.0"
    assert res_clamp.scores_by_student[4].is_tu is True


def test_linear_mode_exact_decimal_and_zero_as_tu_exclusion() -> None:
    # Student 1 has real=0; eligible non-zero range is [20, 100] -> target [80, 90]
    entries = [
        ScoreInput(1, "SCORED", Decimal("0"), "CBT_XLS"),
        ScoreInput(2, "SCORED", Decimal("20"), "CBT_XLS"),
        ScoreInput(3, "SCORED", Decimal("60"), "CBT_XLS"),  # midpoint -> 85.0
        ScoreInput(4, "SCORED", Decimal("100"), "CBT_XLS"),
        ScoreInput(5, "TU", None, "CBT_XLS"),
    ]

    # zero_as_tu=False -> actual_min_real is 0, so 20 maps to 80 + (20/100)*10 = 82
    rule_keep_zero = ConversionRule(
        id=None, session_id=1, scope="GLOBAL", grade_level=None, subject_id=None,
        mode="LINEAR", min_target=Decimal("80"), max_target=Decimal("90"),
        decimal_places=0, zero_as_tu=False,
    )
    res_keep = convert_subject_scores(entries, rule_keep_zero)
    assert res_keep.actual_min_real == Decimal("0")
    assert res_keep.actual_max_real == Decimal("100")
    assert res_keep.scores_by_student[1].display_value == "80"
    assert res_keep.scores_by_student[2].display_value == "82"
    assert res_keep.scores_by_student[3].display_value == "86"
    assert res_keep.scores_by_student[4].display_value == "90"

    # zero_as_tu=True -> Student 1 becomes TU AND is excluded from min_real!
    # Now actual_min_real is 20, so 20 -> 80, 60 -> 85, 100 -> 90!
    rule_zero_tu = ConversionRule(
        id=None, session_id=1, scope="GLOBAL", grade_level=None, subject_id=None,
        mode="LINEAR", min_target=Decimal("80"), max_target=Decimal("90"),
        decimal_places=0, zero_as_tu=True,
    )
    res_ztu = convert_subject_scores(entries, rule_zero_tu)
    assert res_ztu.actual_min_real == Decimal("20")
    assert res_ztu.actual_max_real == Decimal("100")
    assert res_ztu.zero_as_tu_count == 1
    assert res_ztu.tu_count == 2
    assert res_ztu.scores_by_student[1].display_value == "TU"
    assert res_ztu.scores_by_student[1].is_zero_as_tu is True
    assert res_ztu.scores_by_student[2].display_value == "80"
    assert res_ztu.scores_by_student[3].display_value == "85"
    assert res_ztu.scores_by_student[4].display_value == "90"


def test_linear_mode_equal_min_max_edge_case() -> None:
    rule = ConversionRule(
        id=None, session_id=1, scope="GLOBAL", grade_level=None, subject_id=None,
        mode="LINEAR", min_target=Decimal("80"), max_target=Decimal("90"),
        decimal_places=0, zero_as_tu=False,
    )
    # All students have identical positive score (e.g. 75) -> map to max_target (90)
    res_pos = convert_subject_scores(
        [ScoreInput(1, "SCORED", Decimal("75"), "CBT_XLS"), ScoreInput(2, "SCORED", Decimal("75"), "CBT_XLS")],
        rule,
    )
    assert res_pos.scores_by_student[1].display_value == "90"
    assert res_pos.scores_by_student[2].display_value == "90"

    # All students have score 0 -> map to min_target (80)
    res_zero = convert_subject_scores(
        [ScoreInput(1, "SCORED", Decimal("0"), "CBT_XLS")],
        rule,
    )
    assert res_zero.scores_by_student[1].display_value == "80"


def test_linear_manual_override_clamps_out_of_range_scores() -> None:
    rule = ConversionRule(
        id=None, session_id=1, scope="GLOBAL", grade_level=None, subject_id=None,
        mode="LINEAR", min_target=Decimal("80"), max_target=Decimal("90"),
        min_real_override=Decimal("20"), max_real_override=Decimal("80"),
        decimal_places=0, zero_as_tu=False,
    )
    entries = [
        ScoreInput(1, "SCORED", Decimal("10"), "CBT_XLS"),  # below override min -> clamp to 80
        ScoreInput(2, "SCORED", Decimal("50"), "CBT_XLS"),  # midpoint -> 85
        ScoreInput(3, "SCORED", Decimal("95"), "CBT_XLS"),  # above override max -> clamp to 90
    ]
    res = convert_subject_scores(entries, rule)
    assert res.scores_by_student[1].display_value == "80"
    assert res.scores_by_student[2].display_value == "85"
    assert res.scores_by_student[3].display_value == "90"


def test_master_import_scores_bypass_conversion_and_linear_bounds() -> None:
    # Student 1 & 2 are CBT_XLS [40, 80]; Student 3 is MASTER_IMPORT = 99 (already converted)
    # MASTER_IMPORT must NOT pull max_real to 99 and must NOT be re-converted!
    entries = [
        ScoreInput(1, "SCORED", Decimal("40"), "CBT_XLS"),
        ScoreInput(2, "SCORED", Decimal("80"), "CBT_XLS"),
        ScoreInput(3, "SCORED", Decimal("99"), "MASTER_IMPORT"),
    ]
    rule = ConversionRule(
        id=None, session_id=1, scope="GLOBAL", grade_level=None, subject_id=None,
        mode="LINEAR", min_target=Decimal("80"), max_target=Decimal("90"),
        decimal_places=0, zero_as_tu=False,
    )
    res = convert_subject_scores(entries, rule)
    assert res.bypass_count == 1
    assert res.actual_min_real == Decimal("40")
    assert res.actual_max_real == Decimal("80")
    assert res.scores_by_student[1].display_value == "80"
    assert res.scores_by_student[2].display_value == "90"
    assert res.scores_by_student[3].display_value == "99"
    assert res.scores_by_student[3].is_bypassed is True


def test_three_layer_rule_hierarchy_and_validation(db_conn: sqlite3.Connection) -> None:
    session_id, subjects = _create_session_and_subjects(db_conn)
    id_x_indo = subjects["X:INDONESIA"]
    id_x_mat = subjects["X:MATEMATIKA"]
    id_xi_pkk = subjects["XI:PKK"]

    # Default fallback when no rule exists
    assert resolve_effective_rule(db_conn, session_id, "X", id_x_indo).scope == "DEFAULT"

    # Global rule
    g_rule = upsert_conversion_rule(db_conn, session_id, scope="GLOBAL", mode="CLAMP", min_target=75, max_target=95)
    assert resolve_effective_rule(db_conn, session_id, "X", id_x_indo).id == g_rule.id
    assert resolve_effective_rule(db_conn, session_id, "XI", id_xi_pkk).id == g_rule.id

    # Grade rule overrides Global for X only
    grade_x = upsert_conversion_rule(
        db_conn, session_id, scope="GRADE", grade_level="X", mode="LINEAR", min_target=80, max_target=90
    )
    assert resolve_effective_rule(db_conn, session_id, "X", id_x_indo).id == grade_x.id
    assert resolve_effective_rule(db_conn, session_id, "X", id_x_mat).id == grade_x.id
    assert resolve_effective_rule(db_conn, session_id, "XI", id_xi_pkk).id == g_rule.id

    # Subject rule overrides Grade for X:INDONESIA only
    subj_indo = upsert_conversion_rule(
        db_conn, session_id, scope="SUBJECT", subject_id=id_x_indo, mode="LINEAR", min_target=80, max_target=86, zero_as_tu=True
    )
    assert resolve_effective_rule(db_conn, session_id, "X", id_x_indo).id == subj_indo.id
    assert resolve_effective_rule(db_conn, session_id, "X", id_x_mat).id == grade_x.id

    # Upsert updates in-place without duplicating
    updated = upsert_conversion_rule(
        db_conn, session_id, scope="SUBJECT", subject_id=id_x_indo, mode="LINEAR", min_target=81, max_target=87
    )
    assert updated.id == subj_indo.id
    assert updated.min_target == Decimal("81")

    # Deleting subject rule falls back cleanly to Grade X
    assert delete_conversion_rule(db_conn, session_id, subj_indo.id) is True
    assert resolve_effective_rule(db_conn, session_id, "X", id_x_indo).id == grade_x.id

    # Invalid ranges raise ValueError
    with pytest.raises(ValueError):
        upsert_conversion_rule(db_conn, session_id, scope="GLOBAL", mode="LINEAR", min_target=90, max_target=80)
    with pytest.raises(ValueError):
        upsert_conversion_rule(
            db_conn, session_id, scope="GLOBAL", mode="LINEAR",
            min_target=80, max_target=90, min_real_override=80, max_real_override=20
        )


def test_bulk_grade_mode_with_independent_bounds_and_atomic_validation(db_conn: sqlite3.Connection) -> None:
    session_id, subjects = _create_session_and_subjects(db_conn)
    upsert_conversion_rule(db_conn, session_id, scope="GLOBAL", mode="REAL")
    subject_override = upsert_conversion_rule(
        db_conn, session_id, scope="SUBJECT", subject_id=subjects["X:INDONESIA"],
        mode="CLAMP", min_target=75, max_target=95,
    )
    saved = upsert_grade_rules_bulk(
        db_conn, session_id, mode="LINEAR",
        targets={"X": ("80", "90"), "XI": ("84", "90"), "XII": ("86", "92")},
        zero_as_tu_by_grade={"XII": False},
        decimal_places=1, zero_as_tu=True,
    )
    assert [rule.grade_level for rule in saved] == ["X", "XI", "XII"]
    assert [rule.min_target for rule in saved] == [Decimal("80"), Decimal("84"), Decimal("86")]
    assert all(rule.mode == "LINEAR" for rule in saved)
    assert [rule.zero_as_tu for rule in saved] == [True, True, False]
    assert resolve_effective_rule(db_conn, session_id, "X", subjects["X:INDONESIA"]).id == subject_override.id
    assert resolve_effective_rule(db_conn, session_id, "X", subjects["X:MATEMATIKA"]).id == saved[0].id
    assert resolve_effective_rule(db_conn, session_id, "XI", subjects["XI:PKK"]).id == saved[1].id

    with pytest.raises(ValueError, match="min_target"):
        upsert_grade_rules_bulk(
            db_conn, session_id, mode="CLAMP",
            targets={"X": ("81", "91"), "XI": ("99", "90"), "XII": ("87", "93")},
        )
    unchanged = db_conn.execute(
        "SELECT min_target FROM conversion_rules WHERE session_id = ? AND scope = 'GRADE' AND grade_level = 'X'",
        (session_id,),
    ).fetchone()
    assert unchanged["min_target"] == "80"


def test_preview_subject_conversion_returns_stats_and_samples(db_conn: sqlite3.Connection) -> None:
    session_id, subjects = _create_session_and_subjects(db_conn)
    subj_id = subjects["X:INDONESIA"]
    now = "2026-12-09T12:00:00+00:00"

    for idx, (code, name, status, score) in enumerate(
        [
            ("101", "SISWA A", "SCORED", "20"),
            ("102", "SISWA B", "SCORED", "60"),
            ("103", "SISWA C", "SCORED", "100"),
            ("104", "SISWA D", "TU", None),
        ],
        start=1,
    ):
        stu_id = int(
            db_conn.execute(
                "INSERT INTO students (session_id, grade_level, participant_code, full_name, full_name_norm, "
                "class_label_raw, class_name, exam_shift, sort_order, created_at) "
                "VALUES (?, 'X', ?, ?, ?, 'X RPL / Sesi - 1', 'X RPL', 'Sesi - 1', ?, ?)",
                (session_id, code, name, name, idx, now),
            ).lastrowid
        )
        db_conn.execute(
            "INSERT INTO scores (session_id, student_id, subject_id, status, score_real, source_type, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'CBT_XLS', ?)",
            (session_id, stu_id, subj_id, status, score, now),
        )
    db_conn.commit()

    upsert_conversion_rule(
        db_conn, session_id, scope="GRADE", grade_level="X", mode="LINEAR", min_target=80, max_target=90
    )
    prev = preview_subject_conversion(db_conn, session_id, subj_id, sample_limit=10)
    assert prev.actual_min_real == "20"
    assert prev.actual_max_real == "100"
    assert prev.min_converted == "80"
    assert prev.max_converted == "90"
    assert prev.tu_count == 1
    assert len(prev.samples) == 4
