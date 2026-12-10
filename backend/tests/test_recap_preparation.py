"""Recap presentation and ordering must round-trip to the exported workbook."""

from io import BytesIO

import openpyxl
from fastapi.testclient import TestClient

from app.db.connection import get_connection
from app.main import create_app
from app.services.snapshot_service import create_snapshot, restore_snapshot
from app.services.xlsx_exporter import export_session_xlsx


def test_recap_format_and_row_order_match_excel_and_survive_snapshot(tmp_path) -> None:
    db_path = tmp_path / "prepared.db"
    client = TestClient(create_app(db_path=db_path, staging_dir=tmp_path / "staging"))
    session_id = client.post("/api/sessions", json={"name": "PAS Tata Nilai"}).json()["id"]
    conn = get_connection(db_path)
    now = "2026-12-10T00:00:00+00:00"
    try:
        students = []
        for order, name in enumerate(("ANI", "BUDI", "CITRA"), start=1):
            students.append(conn.execute(
                "INSERT INTO students (session_id, grade_level, participant_code, full_name, full_name_norm, "
                "class_label_raw, class_name, sort_order, created_at) "
                "VALUES (?, 'X', ?, ?, ?, 'X RPL', 'X RPL', ?, ?)",
                (session_id, str(order), name, name, order, now),
            ).lastrowid)
        subjects = []
        for order, name in enumerate(("MATEMATIKA", "AGAMA"), start=1):
            subjects.append(conn.execute(
                "INSERT INTO subjects (session_id, grade_level, canonical_key, display_name, sort_order, created_at) "
                "VALUES (?, 'X', ?, ?, ?, ?)", (session_id, name, name, order, now),
            ).lastrowid)
        conn.execute(
            "INSERT INTO scores (session_id, student_id, subject_id, status, score_real, source_type, updated_at) "
            "VALUES (?, ?, ?, 'SCORED', '88', 'MANUAL', ?)", (session_id, students[0], subjects[0], now),
        )
        conn.commit()

        url = f"/api/sessions/{session_id}/recap/styles"
        base = {"grade_level": "X"}
        def save(payload):
            response = client.put(url, json={**base, **payload})
            assert response.status_code == 200, response.text

        save({"scope": "COLUMN", "subject_ids": [subjects[0]], "background_color": "#DBEAFE"})
        save({"scope": "ROW", "student_ids": [students[0]], "background_color": "#FEF08A", "text_color": "#BE123C"})
        save({"scope": "CELL", "cells": [{"student_id": students[0], "subject_id": subjects[0]}],
              "background_color": "#FCE7F3", "bold": True})
        save({"scope": "CELL", "cells": [{"student_id": students[1], "subject_id": subjects[1]}],
              "background_color": "#0B1B33"})
        recap = client.get(f"/api/sessions/{session_id}/recap/X").json()
        assert recap["formatting"]["cells"][f"{students[0]}:{subjects[0]}"]["background_color"] == "#FCE7F3"

        def workbook():
            return openpyxl.load_workbook(BytesIO(export_session_xlsx(conn, session_id, grades=["X"]).content))

        book = workbook()
        sheet = book.active
        assert sheet["E2"].fill.fgColor.rgb.endswith("DBEAFE")
        assert sheet["A3"].fill.fgColor.rgb.endswith("FEF08A")
        assert sheet["E3"].fill.fgColor.rgb.endswith("FCE7F3")
        assert sheet["E3"].font.color.rgb.endswith("BE123C")
        assert sheet["E3"].font.bold is True
        assert sheet["F3"].fill.fgColor.rgb.endswith("FEF08A")
        assert sheet["E4"].fill.fgColor.rgb.endswith("DBEAFE")
        assert sheet["F4"].fill.fgColor.rgb.endswith("0B1B33")
        assert sheet["F4"].font.color.rgb.endswith("FFFFFF")
        book.close()

        move = client.post(f"/api/sessions/{session_id}/recap/rows/move", json={
            "grade_level": "X", "student_ids": [students[2]], "direction": "UP",
        })
        assert move.status_code == 200 and move.json()["moved"] is True
        book = workbook()
        assert [book.active.cell(row, 3).value for row in (3, 4, 5)] == ["ANI", "CITRA", "BUDI"]
        book.close()

        reorder = client.post(f"/api/sessions/{session_id}/subjects/reorder", json={
            "grade_level": "X", "subject_ids": [subjects[1], subjects[0]],
        })
        assert reorder.status_code == 200, reorder.text
        book = workbook()
        assert [book.active.cell(2, column).value for column in (5, 6)] == ["AGAMA", "MATEMATIKA"]
        assert book.active["F3"].value == 88
        assert book.active["F3"].fill.fgColor.rgb.endswith("FCE7F3")
        book.close()

        snapshot_id = create_snapshot(conn, session_id, "Sudah ditata")
        save({"scope": "CELL", "cells": [{"student_id": students[0], "subject_id": subjects[0]}], "clear": True})
        assert f"{students[0]}:{subjects[0]}" not in client.get(f"/api/sessions/{session_id}/recap/X").json()["formatting"]["cells"]
        restore_snapshot(conn, session_id, snapshot_id)
        book = workbook()
        assert book.active["F3"].fill.fgColor.rgb.endswith("FCE7F3")
        assert [book.active.cell(row, 3).value for row in (3, 4, 5)] == ["ANI", "CITRA", "BUDI"]
        book.close()

        invalid = client.put(url, json={**base, "scope": "ROW", "student_ids": [students[0]], "background_color": "red"})
        assert invalid.status_code == 400
        wrong_grade = client.put(url, json={"grade_level": "XI", "scope": "ROW", "student_ids": [students[0]], "bold": True})
        assert wrong_grade.status_code == 400
        client.post(f"/api/sessions/{session_id}/lock")
        assert client.put(url, json={**base, "scope": "ROW", "student_ids": [students[0]], "bold": True}).status_code == 423
        assert client.post(f"/api/sessions/{session_id}/recap/rows/move", json={
            "grade_level": "X", "student_ids": [students[0]], "direction": "DOWN",
        }).status_code == 423
    finally:
        conn.close()
