"""Tests for Finalize/Lock Session (non-destructive v1->v2 migration & HTTP 423 guards)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.db.connection import get_connection
from app.db.migrations import (
    MIGRATION_V1_SQL,
    SCHEMA_VERSION,
    get_schema_version,
    run_migrations,
)
from app.main import create_app


def test_non_destructive_migration_v1_to_v2_preserves_existing_data(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy_v1.db"
    conn = get_connection(db_file)
    try:
        # Simulate an existing v1 database with live exam data
        conn.executescript(MIGRATION_V1_SQL)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA user_version = 1;")
        now = "2026-12-09T12:00:00+00:00"

        sid = int(
            conn.execute(
                "INSERT INTO exam_sessions (name, academic_year, semester, is_active, created_at, updated_at) "
                "VALUES ('PAS Legacy V1', '2026/2027', 'Ganjil', 1, ?, ?)",
                (now, now),
            ).lastrowid
        )
        stu_id = int(
            conn.execute(
                "INSERT INTO students (session_id, grade_level, participant_code, full_name, full_name_norm, "
                "class_label_raw, class_name, exam_shift, sort_order, created_at) "
                "VALUES (?, 'X', '20261424', 'ACHMAD NURCAHYO', 'ACHMAD NURCAHYO', 'X RPL / Sesi - 1', 'X RPL', 'Sesi - 1', 1, ?)",
                (sid, now),
            ).lastrowid
        )
        subj_id = int(
            conn.execute(
                "INSERT INTO subjects (session_id, grade_level, canonical_key, display_name, sort_order, created_at) "
                "VALUES (?, 'X', 'INDONESIA', 'INDONESIA', 1, ?)",
                (sid, now),
            ).lastrowid
        )
        conn.execute(
            "INSERT INTO scores (session_id, student_id, subject_id, status, score_real, source_type, updated_at) "
            "VALUES (?, ?, ?, 'SCORED', '82.5', 'CBT_XLS', ?)",
            (sid, stu_id, subj_id, now),
        )
        conn.commit()

        assert get_schema_version(conn) == 1

        # Upgrade v1 -> v2 (and run again to verify idempotency)
        assert run_migrations(conn) == SCHEMA_VERSION
        assert run_migrations(conn) == SCHEMA_VERSION

        sess = conn.execute("SELECT * FROM exam_sessions WHERE id = ?", (sid,)).fetchone()
        assert sess["name"] == "PAS Legacy V1"
        assert sess["is_locked"] == 0
        assert sess["locked_at"] is None

        score = conn.execute(
            "SELECT score_real FROM scores WHERE student_id = ? AND subject_id = ?",
            (stu_id, subj_id),
        ).fetchone()
        assert score["score_real"] == "82.5"
    finally:
        conn.close()


def test_session_lock_enforces_423_on_mutations_and_allows_read_only_archive(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "lock_api.db"
    app = create_app(db_path=db_file, staging_dir=tmp_path / "staging")
    client = TestClient(app)

    # 1. Create session & seed minimal data directly so this test runs cleanly in CI too
    r_sess = client.post("/api/sessions", json={"name": "PAS Lock Test"})
    assert r_sess.status_code == 201
    session_id = r_sess.json()["id"]
    assert r_sess.json()["is_locked"] is False
    assert r_sess.json()["locked_at"] is None

    conn = get_connection(db_file)
    try:
        now = "2026-12-09T12:00:00+00:00"
        stu_id = int(
            conn.execute(
                "INSERT INTO students (session_id, grade_level, participant_code, full_name, full_name_norm, "
                "class_label_raw, class_name, exam_shift, sort_order, created_at) "
                "VALUES (?, 'X', '20260001', 'SISWA ARSIP', 'SISWA ARSIP', 'X RPL / Sesi - 1', 'X RPL', 'Sesi - 1', 1, ?)",
                (session_id, now),
            ).lastrowid
        )
        subj_id = int(
            conn.execute(
                "INSERT INTO subjects (session_id, grade_level, canonical_key, display_name, sort_order, created_at) "
                "VALUES (?, 'X', 'INDONESIA', 'INDONESIA', 1, ?)",
                (session_id, now),
            ).lastrowid
        )
        alias_id = int(
            conn.execute(
                "INSERT INTO subject_aliases (session_id, grade_level, raw_name_norm, subject_id) "
                "VALUES (?, 'X', 'B. INDONESIA', ?)",
                (session_id, subj_id),
            ).lastrowid
        )
        conn.execute(
            "INSERT INTO scores (session_id, student_id, subject_id, status, score_real, source_type, updated_at) "
            "VALUES (?, ?, ?, 'SCORED', '75.5', 'CBT_XLS', ?)",
            (session_id, stu_id, subj_id, now),
        )
        conn.commit()
        from app.services.snapshot_service import create_snapshot

        snap_id = create_snapshot(conn, session_id, "Checkpoint awal")
    finally:
        conn.close()

    # Add a conversion rule before locking
    r_rule = client.put(
        f"/api/sessions/{session_id}/conversions",
        json={"scope": "GLOBAL", "mode": "REAL", "decimal_places": 0},
    )
    assert r_rule.status_code == 200
    rule_id = r_rule.json()["id"]

    # 2. LOCK session
    r_lock = client.post(f"/api/sessions/{session_id}/lock")
    assert r_lock.status_code == 200
    assert r_lock.json()["is_locked"] is True
    assert r_lock.json()["locked_at"] is not None

    # Verify overview reflects lock state
    r_ov = client.get(f"/api/sessions/{session_id}/overview")
    assert r_ov.status_code == 200
    assert r_ov.json()["session"]["is_locked"] is True

    # 3. ALL mutation endpoints MUST return 423 Locked!
    mutations = [
        client.patch(f"/api/sessions/{session_id}", json={"name": "Coba Ubah"}),
        client.delete(f"/api/sessions/{session_id}"),
        client.patch(f"/api/sessions/{session_id}/subjects/{subj_id}", json={"display_name": "B. INDO"}),
        client.post(
            f"/api/sessions/{session_id}/subjects/reorder",
            json={"grade_level": "X", "subject_ids": [subj_id]},
        ),
        client.delete(f"/api/sessions/{session_id}/aliases/{alias_id}"),
        client.post(
            f"/api/sessions/{session_id}/imports/cbt/preview",
            files=[("files", ("dummy.xls", b"dummy", "application/vnd.ms-excel"))],
        ),
        client.post(
            f"/api/sessions/{session_id}/imports/cbt/repreview",
            json={"preview_token": "0" * 32},
        ),
        client.post(
            f"/api/sessions/{session_id}/imports/cbt/commit",
            json={"preview_token": "0" * 32},
        ),
        client.post(
            f"/api/sessions/{session_id}/imports/master/preview",
            files={"file": ("dummy.xlsx", b"dummy", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        ),
        client.post(
            f"/api/sessions/{session_id}/imports/master/commit",
            json={"preview_token": "0" * 32, "include_scores": False},
        ),
        client.patch(
            f"/api/sessions/{session_id}/scores/manual",
            json={"student_id": stu_id, "subject_id": subj_id, "action": "SET_SCORE", "score_real": "90"},
        ),
        client.put(
            f"/api/sessions/{session_id}/conversions",
            json={"scope": "GLOBAL", "mode": "CLAMP", "min_target": "75", "max_target": "95"},
        ),
        client.delete(f"/api/sessions/{session_id}/conversions/{rule_id}"),
        client.post(f"/api/sessions/{session_id}/snapshots/{snap_id}/restore", json={}),
    ]
    for resp in mutations:
        assert resp.status_code == 423, f"Diharapkan 423, dapat {resp.status_code}: {resp.text}"
        assert "Terkunci" in resp.json()["detail"]

    # 4. ALL Read-Only Archive endpoints MUST remain 200 OK!
    assert client.get("/api/sessions").status_code == 200
    assert client.post(f"/api/sessions/{session_id}/activate").status_code == 200
    assert client.get(f"/api/sessions/{session_id}/overview").status_code == 200
    assert client.get(f"/api/sessions/{session_id}/recap/X").status_code == 200
    assert client.get(f"/api/sessions/{session_id}/conversions").status_code == 200
    assert (
        client.post(
            f"/api/sessions/{session_id}/conversions/preview",
            json={"subject_id": subj_id},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/sessions/{session_id}/export",
            json={"export_mode": "CONVERTED", "grades": ["X"]},
        ).status_code
        == 200
    )
    assert client.get(f"/api/sessions/{session_id}/batches").status_code == 200
    assert client.get(f"/api/sessions/{session_id}/snapshots").status_code == 200

    # 5. UNLOCK session -> mutations allowed again!
    r_unlock = client.post(f"/api/sessions/{session_id}/unlock")
    assert r_unlock.status_code == 200
    assert r_unlock.json()["is_locked"] is False
    assert r_unlock.json()["locked_at"] is None

    assert client.patch(f"/api/sessions/{session_id}", json={"name": "PAS Revisi Darurat"}).status_code == 200
    assert (
        client.patch(
            f"/api/sessions/{session_id}/scores/manual",
            json={"student_id": stu_id, "subject_id": subj_id, "action": "SET_SCORE", "score_real": "88"},
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/sessions/{session_id}/conversions",
            json={"scope": "GLOBAL", "mode": "CLAMP", "min_target": "75", "max_target": "95"},
        ).status_code
        == 200
    )
