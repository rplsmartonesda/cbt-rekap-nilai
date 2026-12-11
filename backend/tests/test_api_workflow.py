"""End-to-end integration tests for the FastAPI REST API workflow."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

from app.config import APP_NAME, APP_VERSION
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    app = create_app(
        db_path=tmp_path / "api_test.db",
        staging_dir=tmp_path / "staging",
    )
    return TestClient(app)


def test_full_api_workflow_with_real_samples(tmp_path: Path, sample_data_dir: Path) -> None:
    client = _make_client(tmp_path)

    # 1. System health & info
    r_health = client.get("/api/system/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"status": "ok", "app_version": APP_VERSION}

    r_info = client.get("/api/system/info")
    assert r_info.status_code == 200
    info = r_info.json()
    assert info["app_name"] == APP_NAME
    assert info["app_version"] == APP_VERSION
    assert info["active_session_id"] is None

    # 2. Create session & check activation
    r_sess = client.post(
        "/api/sessions",
        json={"name": "PAS Ganjil 26/27", "academic_year": "2026/2027", "semester": "Ganjil"},
    )
    assert r_sess.status_code == 201
    session_id = r_sess.json()["id"]
    assert r_sess.json()["is_active"] is True

    # Duplicate session name -> friendly Indonesian 409
    r_dup = client.post("/api/sessions", json={"name": "PAS Ganjil 26/27"})
    assert r_dup.status_code == 409

    # Deactivate & re-activate session cleanly (archive without deleting data)
    r_deact = client.post(f"/api/sessions/{session_id}/deactivate")
    assert r_deact.status_code == 200
    assert r_deact.json()["is_active"] is False
    assert client.get("/api/system/info").json()["active_session_id"] is None

    r_react = client.post(f"/api/sessions/{session_id}/activate")
    assert r_react.status_code == 200
    assert r_react.json()["is_active"] is True

    # 3. Upload 3 real .xls CBT files -> preview -> repreview -> commit
    xls_paths = [
        sample_data_dir / "Daftar Nilai Ujian B. Indonesia X 07122026 152901.xls",
        sample_data_dir / "Daftar Nilai Ujian PKK XI 07122026 153024.xls",
        sample_data_dir / "Daftar Nilai Ujian B. Indonesia XII 07122026 152843.xls",
    ]
    multipart = [
        ("files", (p.name, p.read_bytes(), "application/vnd.ms-excel"))
        for p in xls_paths
    ]
    r_prev = client.post(f"/api/sessions/{session_id}/imports/cbt/preview", files=multipart)
    assert r_prev.status_code == 200
    prev = r_prev.json()
    assert prev["can_commit"] is True
    assert prev["total_files"] == 3
    assert prev["total_new_students"] == 554 + 504 + 574
    preview_token = prev["preview_token"]
    assert (tmp_path / "staging" / preview_token).is_dir()

    # Re-preview using token without re-uploading
    r_reprev = client.post(
        f"/api/sessions/{session_id}/imports/cbt/repreview",
        json={"preview_token": preview_token, "add_new_students": True},
    )
    assert r_reprev.status_code == 200
    assert r_reprev.json()["total_new_students"] == 1632

    # Commit staged files -> staging folder must be cleaned up automatically
    r_commit = client.post(
        f"/api/sessions/{session_id}/imports/cbt/commit",
        json={"preview_token": preview_token, "add_new_students": True},
    )
    assert r_commit.status_code == 200
    committed = r_commit.json()
    assert committed["batch_id"] is not None
    assert committed["snapshot_id"] is not None
    assert not (tmp_path / "staging" / preview_token).exists()

    # Check overview statistics
    r_ov = client.get(f"/api/sessions/{session_id}/overview")
    assert r_ov.status_code == 200
    grades_ov = {g["grade_level"]: g for g in r_ov.json()["grades"]}
    assert grades_ov["X"]["student_count"] == 554
    assert grades_ov["XI"]["student_count"] == 504
    assert grades_ov["XII"]["student_count"] == 574

    # 4. Query /recap/X, /recap/XI, /recap/XII + filter & search
    r_rec_x = client.get(f"/api/sessions/{session_id}/recap/X?view_mode=REAL")
    assert r_rec_x.status_code == 200
    rec_x = r_rec_x.json()
    assert rec_x["total_students"] == 554
    assert len(rec_x["subjects"]) == 1
    subj_x_id = rec_x["subjects"][0]["id"]

    # First student 20261424 has real score 72.5
    first_row = rec_x["rows"][0]
    assert first_row["participant_code"] == "20261424"
    assert first_row["cells"][str(subj_x_id)]["real_value"] == "72.5"
    assert first_row["cells"][str(subj_x_id)]["display_value"] == "72.5"

    # Filter by class_name and search query
    r_filt = client.get(f"/api/sessions/{session_id}/recap/X?class_name=X%20RPL&q=ACHMAD")
    assert r_filt.status_code == 200
    assert r_filt.json()["filtered_students"] >= 1
    assert all(row["class_name"] == "X RPL" for row in r_filt.json()["rows"])

    # 5. Set LINEAR conversion rule [80..90] with zero_as_tu=True for GRADE X
    r_rule = client.put(
        f"/api/sessions/{session_id}/conversions",
        json={
            "scope": "GRADE",
            "grade_level": "X",
            "mode": "LINEAR",
            "min_target": "80",
            "max_target": "90",
            "decimal_places": 0,
            "zero_as_tu": True,
        },
    )
    assert r_rule.status_code == 200

    # Live conversion simulator preview
    r_sim = client.post(
        f"/api/sessions/{session_id}/conversions/preview",
        json={"subject_id": subj_x_id},
    )
    assert r_sim.status_code == 200
    sim = r_sim.json()
    assert sim["zero_as_tu_count"] == 3
    assert sim["min_converted"] == "80"
    assert sim["max_converted"] == "90"

    # Verify /recap/X?view_mode=CONVERTED reflects converted scores while real stays 72.5
    r_rec_conv = client.get(f"/api/sessions/{session_id}/recap/X?view_mode=CONVERTED")
    assert r_rec_conv.status_code == 200
    cell_first = r_rec_conv.json()["rows"][0]["cells"][str(subj_x_id)]
    assert cell_first["real_value"] == "72.5"
    assert int(cell_first["display_value"]) >= 80
    assert int(cell_first["display_value"]) <= 90

    # 6. Manual edit 1 cell -> SET_SCORE, then verify MANUAL source_type
    stu_id = first_row["student_id"]
    r_man = client.patch(
        f"/api/sessions/{session_id}/scores/manual",
        json={
            "student_id": stu_id,
            "subject_id": subj_x_id,
            "action": "SET_SCORE",
            "score_real": "95",
        },
    )
    assert r_man.status_code == 200
    assert r_man.json()["source_type"] == "MANUAL"
    assert r_man.json()["score_real"] == "95"

    # Rename subject
    r_ren = client.patch(
        f"/api/sessions/{session_id}/subjects/{subj_x_id}",
        json={"display_name": "INDONESIA"},
    )
    assert r_ren.status_code == 200
    assert r_ren.json()["display_name"] == "INDONESIA"

    # 7. Export .xlsx in BOTH mode (HTTP download + save_to_path)
    r_exp = client.post(
        f"/api/sessions/{session_id}/export",
        json={"export_mode": "BOTH", "grades": ["X", "XI", "XII"], "highlight_tu": True},
    )
    assert r_exp.status_code == 200
    assert "attachment;" in r_exp.headers["content-disposition"]
    wb = openpyxl.load_workbook(BytesIO(r_exp.content))
    assert wb.sheetnames == [
        "KELAS X",
        "KELAS XI",
        "KELAS XII",
        "KELAS X (REAL)",
        "KELAS XI (REAL)",
        "KELAS XII (REAL)",
        "Rekap TU",
    ]
    assert wb["KELAS X"]["E2"].value == "INDONESIA"
    assert wb["KELAS X (REAL)"]["E3"].value == 95
    wb.close()

    # Save directly to path (desktop Save Dialog mode)
    save_target = tmp_path / "exported_desktop.xlsx"
    r_exp_save = client.post(
        f"/api/sessions/{session_id}/export",
        json={"export_mode": "CONVERTED", "save_to_path": str(save_target)},
    )
    assert r_exp_save.status_code == 200
    assert save_target.is_file()
    assert r_exp_save.json()["bytes_written"] == save_target.stat().st_size

    # 8. Check audit batches & snapshots, then restore Undo snapshot!
    r_batches = client.get(f"/api/sessions/{session_id}/batches")
    assert r_batches.status_code == 200
    assert len(r_batches.json()) == 1
    assert len(r_batches.json()[0]["files"]) == 3

    r_snaps = client.get(f"/api/sessions/{session_id}/snapshots")
    assert r_snaps.status_code == 200
    assert len(r_snaps.json()) == 1
    snap_id = r_snaps.json()[0]["id"]

    r_undo = client.post(f"/api/sessions/{session_id}/snapshots/{snap_id}/restore", json={})
    assert r_undo.status_code == 200
    assert r_undo.json()["students_restored"] == 0
    assert r_undo.json()["conversion_rules_kept"] == 1  # GRADE X rule survived restore!

    # Recap now back to 0 students, while audit history & GRADE X rule stay intact
    assert client.get(f"/api/sessions/{session_id}/recap/X").json()["total_students"] == 0
    assert len(client.get(f"/api/sessions/{session_id}/batches").json()) == 1
    assert len(client.get(f"/api/sessions/{session_id}/conversions").json()["rules"]) == 1


def test_master_xlsx_preview_and_commit_api(tmp_path: Path, sample_data_dir: Path) -> None:
    client = _make_client(tmp_path)
    session_id = client.post("/api/sessions", json={"name": "PAS Master API"}).json()["id"]

    master_path = sample_data_dir / "DAFTAR NILAI UJIAN PAS GANJIL 2627.xlsx"
    r_prev = client.post(
        f"/api/sessions/{session_id}/imports/master/preview",
        files={
            "file": (
                master_path.name,
                master_path.read_bytes(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert r_prev.status_code == 200
    prev = r_prev.json()
    assert prev["total_students"] == 1632
    sheets_by_grade = {s["grade_level"]: s for s in prev["sheets"]}
    assert sheets_by_grade["XI"]["anomaly_counts"]["participant_code"] == 460
    token = prev["preview_token"]

    r_commit = client.post(
        f"/api/sessions/{session_id}/imports/master/commit",
        json={"preview_token": token, "include_scores": False},
    )
    assert r_commit.status_code == 200
    assert r_commit.json()["students_imported"] == 1632
    assert r_commit.json()["scores_imported"] == 0
    assert not (tmp_path / "staging" / token).exists()
