"""Tests for persistent Export History (`export_logs`, v2->v3 migration, `has_newer_changes`)."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.db.connection import get_connection
from app.db.migrations import (
    MIGRATION_V1_SQL,
    MIGRATION_V3_SQL,
    SCHEMA_VERSION,
    _apply_migration_v2,
    get_schema_version,
    run_migrations,
)
from app.main import create_app


def test_non_destructive_migration_v2_to_v3_adds_export_logs(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy_v2.db"
    conn = get_connection(db_file)
    try:
        conn.executescript(MIGRATION_V1_SQL)
        _apply_migration_v2(conn)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA user_version = 2;")
        now = "2026-12-09T12:00:00+00:00"
        sid = int(
            conn.execute(
                "INSERT INTO exam_sessions (name, is_active, is_locked, created_at, updated_at) "
                "VALUES ('PAS Legacy V2', 1, 0, ?, ?)",
                (now, now),
            ).lastrowid
        )
        conn.commit()
        assert get_schema_version(conn) == 2

        assert run_migrations(conn) == SCHEMA_VERSION
        assert run_migrations(conn) == SCHEMA_VERSION

        sess = conn.execute("SELECT name FROM exam_sessions WHERE id = ?", (sid,)).fetchone()
        assert sess["name"] == "PAS Legacy V2"
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            ).fetchall()
        }
        assert "export_logs" in tables
    finally:
        conn.close()


def test_export_history_logs_file_exists_newer_changes_and_locked_session(tmp_path: Path) -> None:
    db_file = tmp_path / "exp_hist.db"
    app = create_app(db_path=db_file, staging_dir=tmp_path / "staging")
    client = TestClient(app)

    # Session whose name already starts with "DAFTAR NILAI" (verifies no double prefix)
    r_sess = client.post("/api/sessions", json={"name": "DAFTAR NILAI UJIAN PAS GANJIL 2627"})
    assert r_sess.status_code == 201
    sid = r_sess.json()["id"]

    # Initially empty export history
    r_empty = client.get(f"/api/sessions/{sid}/exports")
    assert r_empty.status_code == 200
    assert r_empty.json()["exports"] == []
    assert r_empty.json()["has_newer_changes"] is False

    # 1. Desktop export (save_to_path) -> logged with actual filename & file_exists=True
    out_file = tmp_path / "Export Custom Name.xlsx"
    r_exp1 = client.post(
        f"/api/sessions/{sid}/export",
        json={"export_mode": "CONVERTED", "grades": ["X", "XI", "XII"], "save_to_path": str(out_file)},
    )
    assert r_exp1.status_code == 200
    assert r_exp1.json()["filename"] == "Export Custom Name.xlsx"
    assert out_file.is_file()

    r_hist1 = client.get(f"/api/sessions/{sid}/exports")
    assert r_hist1.status_code == 200
    h1 = r_hist1.json()
    assert len(h1["exports"]) == 1
    assert h1["exports"][0]["filename"] == "Export Custom Name.xlsx"
    assert h1["exports"][0]["file_exists"] is True
    assert h1["exports"][0]["export_mode"] == "CONVERTED"
    assert h1["has_newer_changes"] is False

    # Simulate user moving/deleting file on disk -> file_exists becomes False
    out_file.unlink()
    r_hist_moved = client.get(f"/api/sessions/{sid}/exports")
    assert r_hist_moved.json()["exports"][0]["file_exists"] is False

    # 2. Mutate conversion rule after export -> has_newer_changes becomes True
    time.sleep(1.05)  # ensure distinct second in ISO timestamp
    r_conv = client.put(
        f"/api/sessions/{sid}/conversions",
        json={"scope": "GLOBAL", "mode": "CLAMP", "min_target": "75", "max_target": "95", "decimal_places": 0},
    )
    assert r_conv.status_code == 200

    r_hist2 = client.get(f"/api/sessions/{sid}/exports")
    assert r_hist2.json()["has_newer_changes"] is True

    # 3. Lock session -> browser download export still works & logs cleanly, clearing has_newer_changes
    assert client.post(f"/api/sessions/{sid}/lock").status_code == 200
    time.sleep(1.05)
    r_exp2 = client.post(
        f"/api/sessions/{sid}/export",
        json={"export_mode": "BOTH", "grades": ["X", "XI", "XII"]},
    )
    assert r_exp2.status_code == 200
    disp = r_exp2.headers.get("content-disposition", "")
    assert "DAFTAR NILAI DAFTAR NILAI" not in disp

    r_hist3 = client.get(f"/api/sessions/{sid}/exports")
    h3 = r_hist3.json()
    assert len(h3["exports"]) == 2
    assert h3["exports"][0]["export_mode"] == "BOTH"
    assert h3["exports"][0]["filename"] == "DAFTAR NILAI UJIAN PAS GANJIL 2627 (KONVERSI & REAL).xlsx"
    assert h3["exports"][0]["saved_path"] is None
    assert h3["has_newer_changes"] is False


def test_tu_only_history_preserves_legacy_exports_and_grade_freshness(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_history.db"
    create_app(db_path=db_path)
    conn = get_connection(db_path)
    try:
        conn.executescript("DROP TABLE export_logs;\n" + MIGRATION_V3_SQL + "\nPRAGMA user_version = 6;")
        conn.execute(
            "INSERT INTO exam_sessions (id, name, created_at, updated_at) VALUES (1, 'PAS', '2026-12-07', '2026-12-08')"
        )
        conn.execute(
            """
            INSERT INTO export_logs (id, session_id, export_mode, filename, sheet_names, bytes_size, created_at)
            VALUES (12, 1, 'REAL', 'Lama.xlsx', '["KELAS X"]', 100, '2026-12-07')
            """
        )
        conn.commit()
    finally:
        conn.close()

    client = TestClient(create_app(db_path=db_path))
    target = tmp_path / "TU.xlsx"
    created = client.post(
        "/api/sessions/1/export", json={"export_mode": "TU_ONLY", "grades": ["X"], "save_to_path": str(target)}
    )
    assert created.status_code == 200, created.text
    assert created.json()["sheet_names"] == ["KELAS X"]
    assert target.is_file()
    history = client.get("/api/sessions/1/exports").json()
    assert history["has_newer_changes"]
    assert [(row["id"], row["export_mode"], row["filename"]) for row in history["exports"]] == [
        (13, "TU_ONLY", "TU.xlsx"), (12, "REAL", "Lama.xlsx"),
    ]
