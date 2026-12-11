"""Excel `.xlsx` export endpoints & persistent export history (HTTP download or native Save Dialog)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import ensure_session_exists, get_db
from app.config import get_data_dir
from app.schemas.api import (
    ExportHistoryResponse,
    ExportLogOut,
    ExportRequest,
    ExportSavedResponse,
)
from app.services.preferences_service import load_display_preferences, validate_hex_color
from app.services.xlsx_exporter import export_session_xlsx

router = APIRouter(prefix="/api/sessions/{session_id}", tags=["exports"])

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _parse_iso_ts(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _get_latest_data_change_at(conn: sqlite3.Connection, session_id: int) -> str | None:
    """Return latest timestamp among session structure, imports, scores, and conversion rules."""
    candidates: list[tuple[datetime, str]] = []
    queries = [
        "SELECT updated_at FROM exam_sessions WHERE id = ?",
        "SELECT MAX(created_at) FROM import_batches WHERE session_id = ?",
        "SELECT MAX(updated_at) FROM scores WHERE session_id = ?",
        "SELECT MAX(updated_at) FROM conversion_rules WHERE session_id = ?",
        "SELECT uploaded_at FROM attendance_workbooks WHERE session_id = ?",
    ]
    for sql in queries:
        row = conn.execute(sql, (session_id,)).fetchone()
        val = row[0] if row and row[0] else None
        parsed = _parse_iso_ts(val)
        if parsed is not None and val is not None:
            candidates.append((parsed, str(val)))
    if not candidates:
        return None
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    return candidates[0][1]


@router.get("/exports", response_model=ExportHistoryResponse)
def list_export_history(
    session_id: int,
    conn: sqlite3.Connection = Depends(get_db),
) -> ExportHistoryResponse:
    ensure_session_exists(conn, session_id)
    rows = conn.execute(
        """
        SELECT id, session_id, export_mode, filename, saved_path, sheet_names, bytes_size, created_at
        FROM export_logs
        WHERE session_id = ?
        ORDER BY id DESC
        """,
        (session_id,),
    ).fetchall()

    items: list[ExportLogOut] = []
    for row in rows:
        try:
            sheets = json.loads(row["sheet_names"]) if row["sheet_names"] else []
        except json.JSONDecodeError:
            sheets = []
        saved_path = row["saved_path"]
        file_exists: bool | None = None
        if saved_path:
            try:
                file_exists = Path(saved_path).is_file()
            except OSError:
                file_exists = False
        items.append(
            ExportLogOut(
                id=int(row["id"]),
                session_id=int(row["session_id"]),
                export_mode=row["export_mode"],
                filename=str(row["filename"]),
                saved_path=saved_path,
                file_exists=file_exists,
                sheet_names=[str(s) for s in sheets],
                bytes_size=int(row["bytes_size"]),
                created_at=str(row["created_at"]),
            )
        )

    latest_change_str = _get_latest_data_change_at(conn, session_id)
    has_newer = False
    latest_grades_export = next((item for item in items if item.export_mode != "TU_ONLY"), None)
    if latest_grades_export is not None and latest_change_str:
        latest_exp_dt = _parse_iso_ts(latest_grades_export.created_at)
        latest_chg_dt = _parse_iso_ts(latest_change_str)
        if latest_exp_dt is not None and latest_chg_dt is not None:
            has_newer = latest_chg_dt > latest_exp_dt

    return ExportHistoryResponse(
        exports=items,
        latest_data_change_at=latest_change_str,
        has_newer_changes=has_newer,
    )


@router.post("/export", response_model=None)
def export_xlsx(
    session_id: int,
    body: ExportRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
) -> Response | ExportSavedResponse:
    ensure_session_exists(conn, session_id)
    prefs_dir = getattr(request.app.state, "lan_data_dir", None) or get_data_dir()
    saved_prefs = load_display_preferences(prefs_dir)
    use_empty_highlight = (
        saved_prefs.highlight_empty_cells
        if body.highlight_empty_cells is None
        else bool(body.highlight_empty_cells)
    )
    resolved_empty_color: str | None = None
    if use_empty_highlight:
        resolved_empty_color = (
            validate_hex_color(body.empty_cell_color)
            if body.empty_cell_color
            else saved_prefs.empty_cell_color
        )

    res = export_session_xlsx(
        conn,
        session_id,
        export_mode=body.export_mode,
        grades=list(body.grades),
        highlight_tu=body.highlight_tu,
        empty_cell_color=resolved_empty_color,
        output_path=body.save_to_path,
    )

    actual_saved_path: str | None = None
    logged_filename = res.filename
    if body.save_to_path:
        actual_path = Path(res.saved_path or body.save_to_path).resolve()
        actual_saved_path = str(actual_path)
        logged_filename = actual_path.name

    # Persist export audit log (allowed even on locked/archived sessions)
    conn.execute(
        """
        INSERT INTO export_logs (
            session_id, export_mode, filename, saved_path, sheet_names, bytes_size, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_id,
            body.export_mode,
            logged_filename,
            actual_saved_path,
            json.dumps(res.sheet_names, ensure_ascii=False),
            len(res.content),
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    conn.commit()

    if actual_saved_path is not None:
        return ExportSavedResponse(
            saved_path=actual_saved_path,
            filename=logged_filename,
            bytes_written=len(res.content),
            sheet_names=res.sheet_names,
        )

    ascii_fallback = res.filename.encode("ascii", errors="ignore").decode("ascii") or "rekap_nilai.xlsx"
    encoded_utf8 = quote(res.filename)
    headers = {
        "Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded_utf8}',
        "X-Export-Sheets": ",".join(res.sheet_names),
    }
    return Response(content=res.content, media_type=XLSX_MEDIA_TYPE, headers=headers)
