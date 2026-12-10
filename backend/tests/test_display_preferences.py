"""Tests for empty-cell color preferences (API persistence + Excel export fill)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.preferences_service import (
    DEFAULT_EMPTY_CELL_COLOR,
    load_display_preferences,
    validate_hex_color,
)


def test_validate_hex_color_normalizes_and_rejects():
    assert validate_hex_color("#fef9c3") == "#FEF9C3"
    assert validate_hex_color("abc") == "#AABBCC"
    for bad in ("#12", "zzzzzz", "", None, 123):
        with pytest.raises(ValueError):
            validate_hex_color(bad)


def _seed(client: TestClient) -> int:
    sid = client.post("/api/sessions", json={"name": "PAS Warna", "set_active": True}).json()["id"]
    return sid


def test_preferences_api_persist_and_validation(tmp_path: Path):
    app = create_app(db_path=tmp_path / "p.db", staging_dir=tmp_path / "st")
    client = TestClient(app)

    r = client.get("/api/system/preferences")
    assert r.status_code == 200
    assert r.json() == {"highlight_empty_cells": False, "empty_cell_color": DEFAULT_EMPTY_CELL_COLOR}

    r = client.put("/api/system/preferences", json={"highlight_empty_cells": True, "empty_cell_color": "fef9c3"})
    assert r.status_code == 200 and r.json()["empty_cell_color"] == "#FEF9C3"
    assert client.get("/api/system/preferences").json()["highlight_empty_cells"] is True
    assert load_display_preferences(tmp_path).empty_cell_color == "#FEF9C3"

    assert client.put("/api/system/preferences", json={"empty_cell_color": "bukan-warna"}).status_code == 400


def test_export_fills_empty_cells_only_when_enabled(tmp_path: Path):
    from app.db.connection import get_connection
    from app.services.xlsx_exporter import export_session_xlsx

    db = tmp_path / "e.db"
    app = create_app(db_path=db, staging_dir=tmp_path / "st")
    client = TestClient(app)
    sid = _seed(client)

    conn = get_connection(db)
    try:
        now = "2026-12-10T00:00:00+00:00"
        for key in ("mtk", "kristen"):
            conn.execute(
                "INSERT INTO subjects (session_id, grade_level, canonical_key, display_name, sort_order, created_at) "
                "VALUES (?, 'X', ?, ?, 1, ?)", (sid, key, key.upper(), now))
        subj = [r[0] for r in conn.execute("SELECT id FROM subjects WHERE session_id=? ORDER BY id", (sid,))]
        conn.execute(
            "INSERT INTO students (session_id, grade_level, participant_code, full_name, full_name_norm, "
            "class_label_raw, class_name, sort_order, created_at) VALUES (?, 'X', '1', 'A', 'a', 'X RPL', 'X RPL', 1, ?)",
            (sid, now))
        stu = conn.execute("SELECT id FROM students WHERE session_id=?", (sid,)).fetchone()[0]
        conn.execute(
                "INSERT INTO scores (session_id, student_id, subject_id, status, score_real, source_type, updated_at) "
                "VALUES (?, ?, ?, 'SCORED', '80', 'CBT_XLS', ?)", (sid, stu, subj[0], now))
        conn.commit()

        def cells(color):
            res = export_session_xlsx(conn, sid, grades=["X"], empty_cell_color=color)
            ws = openpyxl.load_workbook(BytesIO(res.content))["KELAS X"]
            return ws["E3"], ws["F3"]

        scored, empty = cells(None)
        assert empty.value is None and empty.fill.fill_type == "solid"
        assert empty.fill.fgColor.type == "theme"  # warna bawaan acuan sekolah

        scored, empty = cells("#FEF9C3")
        assert empty.value is None
        assert empty.fill.fill_type == "solid" and empty.fill.start_color.rgb.endswith("FEF9C3")
        assert scored.value == 80 and scored.fill.fill_type is None
    finally:
        conn.close()
