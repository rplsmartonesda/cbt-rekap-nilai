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
from app.schemas.api import HealthResponse, SystemInfoResponse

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
