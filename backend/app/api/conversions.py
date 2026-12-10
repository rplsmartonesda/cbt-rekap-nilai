"""Conversion rules CRUD and live simulator preview endpoints."""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import ensure_session_exists, ensure_session_unlocked, get_db
from app.schemas.api import (
    BulkGradeConversionRequest,
    ConversionPreviewRequest,
    ConversionRuleOut,
    ConversionRuleUpsertRequest,
)
from app.services.conversion import (
    ConversionRule,
    delete_conversion_rule,
    list_conversion_rules,
    preview_subject_conversion,
    resolve_effective_rule,
    upsert_conversion_rule,
    upsert_grade_rules_bulk,
)
from app.services.normalization import decimal_to_clean_str, parse_decimal_value

router = APIRouter(prefix="/api/sessions/{session_id}/conversions", tags=["conversions"])


def _rule_to_out(rule: ConversionRule) -> ConversionRuleOut:
    return ConversionRuleOut(
        id=rule.id,
        session_id=rule.session_id,
        scope=rule.scope,
        grade_level=rule.grade_level,
        subject_id=rule.subject_id,
        mode=rule.mode,
        min_target=decimal_to_clean_str(rule.min_target) if rule.min_target is not None else None,
        max_target=decimal_to_clean_str(rule.max_target) if rule.max_target is not None else None,
        min_real_override=(
            decimal_to_clean_str(rule.min_real_override)
            if rule.min_real_override is not None
            else None
        ),
        max_real_override=(
            decimal_to_clean_str(rule.max_real_override)
            if rule.max_real_override is not None
            else None
        ),
        decimal_places=rule.decimal_places,
        zero_as_tu=rule.zero_as_tu,
        updated_at=rule.updated_at,
    )


@router.get("")
def get_conversions(
    session_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    ensure_session_exists(conn, session_id)
    rules = list_conversion_rules(conn, session_id)
    subjects = conn.execute(
        """
        SELECT id, grade_level, display_name
        FROM subjects
        WHERE session_id = ?
        ORDER BY
            CASE grade_level WHEN 'X' THEN 1 WHEN 'XI' THEN 2 ELSE 3 END,
            sort_order,
            id
        """,
        (session_id,),
    ).fetchall()

    effective_by_subject = []
    for sb in subjects:
        subj_id = int(sb["id"])
        grade = str(sb["grade_level"])
        eff = resolve_effective_rule(conn, session_id, grade, subj_id, rules_cache=rules)
        effective_by_subject.append(
            {
                "subject_id": subj_id,
                "grade_level": grade,
                "display_name": str(sb["display_name"]),
                "effective_rule": _rule_to_out(eff).model_dump(),
            }
        )

    return {
        "session_id": session_id,
        "rules": [_rule_to_out(r).model_dump() for r in rules],
        "effective_by_subject": effective_by_subject,
    }


@router.put("", response_model=ConversionRuleOut)
def save_conversion_rule(
    session_id: int,
    body: ConversionRuleUpsertRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> ConversionRuleOut:
    ensure_session_unlocked(conn, session_id)
    rule = upsert_conversion_rule(
        conn,
        session_id,
        scope=body.scope,
        grade_level=body.grade_level,
        subject_id=body.subject_id,
        mode=body.mode,
        min_target=body.min_target,
        max_target=body.max_target,
        min_real_override=body.min_real_override,
        max_real_override=body.max_real_override,
        decimal_places=body.decimal_places,
        zero_as_tu=body.zero_as_tu,
    )
    return _rule_to_out(rule)


@router.put("/grades/bulk", response_model=list[ConversionRuleOut])
def save_grade_rules_bulk(
    session_id: int,
    body: BulkGradeConversionRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> list[ConversionRuleOut]:
    ensure_session_unlocked(conn, session_id)
    targets = {item.grade_level: (item.min_target, item.max_target) for item in body.targets}
    if len(targets) != len(body.targets):
        raise ValueError("Setiap kelas hanya boleh muncul sekali.")
    rules = upsert_grade_rules_bulk(
        conn,
        session_id,
        mode=body.mode,
        targets=targets,
        zero_as_tu_by_grade={item.grade_level: item.zero_as_tu for item in body.targets if item.zero_as_tu is not None},
        min_real_override=body.min_real_override,
        max_real_override=body.max_real_override,
        decimal_places=body.decimal_places,
        zero_as_tu=body.zero_as_tu,
    )
    return [_rule_to_out(rule) for rule in rules]


@router.delete("/{rule_id}")
def remove_conversion_rule(
    session_id: int,
    rule_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, object]:
    ensure_session_unlocked(conn, session_id)
    deleted = delete_conversion_rule(conn, session_id, rule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Aturan konversi ID {rule_id} tidak ditemukan.")
    return {"deleted": True, "rule_id": rule_id}


@router.post("/preview")
def preview_conversion_simulator(
    session_id: int,
    body: ConversionPreviewRequest,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    ensure_session_exists(conn, session_id)

    draft_rule: ConversionRule | None = None
    if body.mode is not None:
        subj = conn.execute(
            "SELECT grade_level FROM subjects WHERE id = ? AND session_id = ?",
            (body.subject_id, session_id),
        ).fetchone()
        if subj is None:
            raise HTTPException(status_code=404, detail=f"Mapel ID {body.subject_id} tidak ditemukan.")
        draft_rule = ConversionRule(
            id=None,
            session_id=session_id,
            scope="SUBJECT",
            grade_level=str(subj["grade_level"]),
            subject_id=body.subject_id,
            mode=body.mode,
            min_target=parse_decimal_value(body.min_target),
            max_target=parse_decimal_value(body.max_target),
            min_real_override=parse_decimal_value(body.min_real_override),
            max_real_override=parse_decimal_value(body.max_real_override),
            decimal_places=body.decimal_places,
            zero_as_tu=body.zero_as_tu,
        )

    prev = preview_subject_conversion(
        conn,
        session_id,
        body.subject_id,
        rule_override=draft_rule,
        sample_limit=body.sample_limit,
    )
    return {
        "subject_id": prev.subject_id,
        "grade_level": prev.grade_level,
        "subject_name": prev.subject_name,
        "effective_rule": _rule_to_out(prev.effective_rule).model_dump(),
        "total_entries": prev.total_entries,
        "eligible_count": prev.eligible_count,
        "tu_count": prev.tu_count,
        "zero_as_tu_count": prev.zero_as_tu_count,
        "bypass_count": prev.bypass_count,
        "actual_min_real": prev.actual_min_real,
        "actual_max_real": prev.actual_max_real,
        "effective_min_real": prev.effective_min_real,
        "effective_max_real": prev.effective_max_real,
        "min_converted": prev.min_converted,
        "max_converted": prev.max_converted,
        "samples": [
            {
                "student_id": s.student_id,
                "participant_code": s.participant_code,
                "full_name": s.full_name,
                "class_name": s.class_name,
                "source_type": s.source_type,
                "status_real": s.status_real,
                "score_real": s.score_real,
                "converted_display": s.converted_display,
                "is_tu": s.is_tu,
                "is_bypassed": s.is_bypassed,
                "is_zero_as_tu": s.is_zero_as_tu,
            }
            for s in prev.samples
        ],
    }
