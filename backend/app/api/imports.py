"""CBT `.xls` batch import & Master `.xlsx` import (2-stage Preview -> Commit)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.api.deps import ensure_session_unlocked, get_db, get_staging_root
from app.schemas.api import CbtCommitRequest, FileOverrideInput, MasterCommitRequest
from app.services.merge_engine import (
    MergeBatchResult,
    MergeFileOverride,
    MergeOptions,
    commit_merge,
    preview_merge,
)
from app.services.normalization import VALID_GRADES
from app.services.staging_service import (
    delete_staged_files,
    load_staged_files,
    save_staged_files,
)
from app.services.xls_parser import parse_cbt_xls_split
from app.services.xlsx_importer import commit_master_import, parse_master_xlsx

router = APIRouter(prefix="/api/sessions/{session_id}/imports", tags=["imports"])


def _build_subjects_by_grade(conn: sqlite3.Connection, session_id: int) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {g: [] for g in VALID_GRADES}
    rows = conn.execute(
        """
        SELECT id, grade_level, canonical_key, display_name
        FROM subjects
        WHERE session_id = ?
        ORDER BY sort_order, id
        """,
        (session_id,),
    ).fetchall()
    for r in rows:
        result[str(r["grade_level"])].append(
            {
                "id": int(r["id"]),
                "canonical_key": str(r["canonical_key"]),
                "display_name": str(r["display_name"]),
            }
        )
    return result


def _overrides_to_map(items: list[FileOverrideInput]) -> dict[int, MergeFileOverride]:
    return {
        item.input_index: MergeFileOverride(
            grade_level=item.grade_level,
            target_subject_id=item.target_subject_id,
            new_subject_name=item.new_subject_name,
        )
        for item in items
    }


def _serialize_batch_result(
    res: MergeBatchResult,
    *,
    preview_token: str | None = None,
    subjects_by_grade: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "session_id": res.session_id,
        "is_dry_run": res.is_dry_run,
        "can_commit": res.can_commit,
        "batch_id": res.batch_id,
        "snapshot_id": res.snapshot_id,
        "total_files": res.total_files,
        "total_matched": res.total_matched,
        "total_new_scored": res.total_new_scored,
        "total_updated_followup": res.total_updated_followup,
        "total_updated_score": res.total_updated_score,
        "total_preserved": res.total_preserved,
        "total_preserved_manual": res.total_preserved_manual,
        "total_new_tu": res.total_new_tu,
        "total_unchanged": res.total_unchanged,
        "total_new_students": res.total_new_students,
        "total_code_heals": res.total_code_heals,
        "total_ambiguous": res.total_ambiguous,
        "total_unmatched": res.total_unmatched,
        "files": [
            {
                "input_index": r.input_index,
                "can_commit": r.can_commit,
                "errors": r.errors,
                **r.to_summary_dict(),
            }
            for r in res.file_reports
        ],
    }
    if preview_token is not None:
        payload["preview_token"] = preview_token
    if subjects_by_grade is not None:
        payload["subjects_by_grade"] = subjects_by_grade
    return payload


@router.post("/cbt/preview")
async def preview_cbt_upload(
    session_id: int,
    files: list[UploadFile] = File(...),
    overrides_json: str | None = Form(default=None),
    add_new_students: bool = Form(default=True),
    auto_heal_codes: bool = Form(default=True),
    overwrite_manual: bool = Form(default=False),
    conn: sqlite3.Connection = Depends(get_db),
    staging_root: Path | None = Depends(get_staging_root),
) -> dict[str, Any]:
    ensure_session_unlocked(conn, session_id)
    if not files:
        raise HTTPException(status_code=400, detail="Pilih minimal 1 file .xls CBT untuk diunggah.")

    raw_files: list[tuple[str, bytes]] = []
    parsed_files = []
    for f in files:
        fname = f.filename or "upload.xls"
        if not fname.lower().endswith(".xls"):
            raise HTTPException(
                status_code=400,
                detail=f"File '{fname}' bukan berformat .xls CBT.",
            )
        content = await f.read()
        raw_files.append((fname, content))
        try:
            parsed_files.extend(parse_cbt_xls_split(content, filename=fname))
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Gagal membaca file '{fname}': {exc}",
            ) from exc

    overrides_map: dict[int, MergeFileOverride] = {}
    if overrides_json:
        try:
            raw_ov = json.loads(overrides_json)
            parsed_ov = [FileOverrideInput.model_validate(item) for item in raw_ov]
            overrides_map = _overrides_to_map(parsed_ov)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Format overrides_json tidak valid: {exc}") from exc

    token = save_staged_files("cbt", session_id, raw_files, staging_root=staging_root)
    options = MergeOptions(
        add_new_students=add_new_students,
        auto_heal_codes=auto_heal_codes,
        overwrite_manual=overwrite_manual,
    )
    res = preview_merge(conn, session_id, parsed_files, overrides=overrides_map, options=options)
    return _serialize_batch_result(
        res,
        preview_token=token,
        subjects_by_grade=_build_subjects_by_grade(conn, session_id),
    )


@router.post("/cbt/repreview")
def repreview_cbt_staged(
    session_id: int,
    body: CbtCommitRequest,
    conn: sqlite3.Connection = Depends(get_db),
    staging_root: Path | None = Depends(get_staging_root),
) -> dict[str, Any]:
    """Re-run dry-run preview on an existing staged token after user tweaks dropdown/options."""
    ensure_session_unlocked(conn, session_id)
    staged = load_staged_files(
        body.preview_token,
        expected_kind="cbt",
        expected_session_id=session_id,
        staging_root=staging_root,
    )
    parsed_files = [p for fname, raw in staged for p in parse_cbt_xls_split(raw, filename=fname)]
    options = MergeOptions(
        add_new_students=body.add_new_students,
        auto_heal_codes=body.auto_heal_codes,
        overwrite_manual=body.overwrite_manual,
    )
    res = preview_merge(
        conn,
        session_id,
        parsed_files,
        overrides=_overrides_to_map(body.overrides),
        options=options,
    )
    return _serialize_batch_result(
        res,
        preview_token=body.preview_token,
        subjects_by_grade=_build_subjects_by_grade(conn, session_id),
    )


@router.post("/cbt/commit")
def commit_cbt_upload(
    session_id: int,
    body: CbtCommitRequest,
    conn: sqlite3.Connection = Depends(get_db),
    staging_root: Path | None = Depends(get_staging_root),
) -> dict[str, Any]:
    ensure_session_unlocked(conn, session_id)
    staged = load_staged_files(
        body.preview_token,
        expected_kind="cbt",
        expected_session_id=session_id,
        staging_root=staging_root,
    )
    parsed_files = [p for fname, raw in staged for p in parse_cbt_xls_split(raw, filename=fname)]
    options = MergeOptions(
        add_new_students=body.add_new_students,
        auto_heal_codes=body.auto_heal_codes,
        overwrite_manual=body.overwrite_manual,
    )
    res = commit_merge(
        conn,
        session_id,
        parsed_files,
        overrides=_overrides_to_map(body.overrides),
        options=options,
    )
    delete_staged_files(body.preview_token, staging_root=staging_root)
    return _serialize_batch_result(res)


@router.post("/master/preview")
async def preview_master_upload(
    session_id: int,
    file: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(get_db),
    staging_root: Path | None = Depends(get_staging_root),
) -> dict[str, Any]:
    ensure_session_unlocked(conn, session_id)
    fname = file.filename or "master.xlsx"
    if not fname.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=400,
            detail=f"File '{fname}' bukan berformat Master .xlsx.",
        )

    content = await file.read()
    try:
        parsed = parse_master_xlsx(content, filename=fname)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal membaca Master .xlsx: {exc}") from exc

    token = save_staged_files("master", session_id, [(fname, content)], staging_root=staging_root)

    sheets_out = []
    for sh in parsed.sheets:
        code_anomalies = [a for a in sh.anomalies if a.kind == "ANOMALOUS_PARTICIPANT_CODE"]
        class_anomalies = [a for a in sh.anomalies if a.kind == "ANOMALOUS_CLASS_NAME"]
        dup_anomalies = [a for a in sh.anomalies if a.kind == "DUPLICATE_PARTICIPANT_CODE"]
        sheets_out.append(
            {
                "sheet_name": sh.sheet_name,
                "grade_level": sh.grade_level,
                "student_count": len(sh.students),
                "subject_count": len(sh.subjects),
                "subjects": [s.display_name for s in sh.subjects],
                "trimmed_headers": [{"raw": raw, "clean": clean} for raw, clean in sh.trimmed_headers],
                "scored_cell_count": sh.scored_cell_count,
                "tu_cell_count": sh.tu_cell_count,
                "whitespace_score_cells": sh.whitespace_score_cells,
                "anomaly_counts": {
                    "total": len(sh.anomalies),
                    "participant_code": len(code_anomalies),
                    "class_name": len(class_anomalies),
                    "duplicate_code": len(dup_anomalies),
                },
                "anomaly_samples": [
                    {
                        "row_number": a.row_number,
                        "kind": a.kind,
                        "value": a.value,
                        "student_name": a.student_name,
                        "message": a.message,
                    }
                    for a in sh.anomalies[:30]
                ],
                "warnings": sh.warnings,
            }
        )

    return {
        "preview_token": token,
        "filename": parsed.filename,
        "total_students": parsed.total_students,
        "total_anomalies": parsed.total_anomalies,
        "warnings": parsed.warnings,
        "sheets": sheets_out,
    }


@router.post("/master/commit")
def commit_master_upload(
    session_id: int,
    body: MasterCommitRequest,
    conn: sqlite3.Connection = Depends(get_db),
    staging_root: Path | None = Depends(get_staging_root),
) -> dict[str, Any]:
    ensure_session_unlocked(conn, session_id)
    staged = load_staged_files(
        body.preview_token,
        expected_kind="master",
        expected_session_id=session_id,
        staging_root=staging_root,
    )
    fname, content = staged[0]
    parsed = parse_master_xlsx(content, filename=fname)
    result = commit_master_import(
        conn,
        session_id,
        parsed,
        include_scores=body.include_scores,
    )
    delete_staged_files(body.preview_token, staging_root=staging_root)
    return {
        "session_id": session_id,
        "filename": fname,
        "include_scores": body.include_scores,
        **result,
    }
