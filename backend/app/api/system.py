"""System health & application metadata endpoints."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_db
from app.config import (
    APP_NAME,
    APP_VERSION,
    get_data_dir,
    get_db_path,
    get_update_manifest_url,
)
from app.schemas.api import (
    DisplayPreferencesOut,
    DisplayPreferencesUpdate,
    HealthResponse,
    SystemInfoResponse,
)
from app.services.preferences_service import (
    DisplayPreferences,
    load_display_preferences,
    save_display_preferences,
    validate_hex_color,
)

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    return HealthResponse(status="ok", app_version=APP_VERSION)


@router.get("/info", response_model=SystemInfoResponse)
def system_info(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
) -> SystemInfoResponse:
    active = conn.execute(
        "SELECT id FROM exam_sessions WHERE is_active = 1 ORDER BY id DESC LIMIT 1"
    ).fetchone()
    db_path = getattr(request.app.state, "db_path", None) or get_db_path()
    return SystemInfoResponse(
        app_name=APP_NAME,
        app_version=APP_VERSION,
        data_dir=str(get_data_dir()),
        db_path=str(db_path),
        update_manifest_url=get_update_manifest_url(),
        active_session_id=int(active["id"]) if active is not None else None,
    )


def _resolve_prefs_dir(request: Request):
    return getattr(request.app.state, "lan_data_dir", None) or get_data_dir()


@router.get("/preferences", response_model=DisplayPreferencesOut)
def get_display_preferences(request: Request) -> DisplayPreferencesOut:
    prefs = load_display_preferences(_resolve_prefs_dir(request))
    return DisplayPreferencesOut(**prefs.to_dict())


@router.put("/preferences", response_model=DisplayPreferencesOut)
def update_display_preferences(
    body: DisplayPreferencesUpdate,
    request: Request,
) -> DisplayPreferencesOut:
    data_dir = _resolve_prefs_dir(request)
    current = load_display_preferences(data_dir)
    next_highlight = (
        current.highlight_empty_cells
        if body.highlight_empty_cells is None
        else bool(body.highlight_empty_cells)
    )
    next_color = (
        current.empty_cell_color
        if body.empty_cell_color is None
        else validate_hex_color(body.empty_cell_color)
    )
    saved = save_display_preferences(
        DisplayPreferences(
            highlight_empty_cells=next_highlight,
            empty_cell_color=next_color,
        ),
        data_dir=data_dir,
    )
    return DisplayPreferencesOut(**saved.to_dict())
