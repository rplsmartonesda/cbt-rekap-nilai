from datetime import date
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app.db.connection import open_db
from app.main import create_app


def _attendance_file() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "X RPL"
    sheet.append(["DAFTAR HADIR PESERTA KELAS X RPL"])
    sheet.append(["NO", "NAMA SISWA", "KELAS", "USERNAME", date(2026, 12, 7), None, None, None, "KETERANGAN"])
    sheet.merge_cells("E2:H2")
    sheet.append([None, None, None, None, "B. INDONESIA", "MATEMATIKA", "B. INGGRIS", "PKK"])
    sheet.append([1, "Alya", "X RPL", 20260001, "-", "Izin", "-", None, "Surat izin"])
    sheet.append([2, "Nanda", "X RPL", None, None, "-", None, "?"])
    sheet.append([3, "Nama berbeda", "X RPL", 20260003, "-", None, None, None])

    daily = workbook.create_sheet("Harian")
    daily.append(["Nama", "Kelas", "NIS", "08/12/2026"])
    daily.append(["Alya", "X RPL", 20260001, "S"])

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def test_attendance_preview_selection_and_export(tmp_path):
    db_path = tmp_path / "test.db"
    client = TestClient(create_app(db_path=db_path, static_dir=tmp_path / "static"))
    with open_db(db_path) as conn:
        conn.execute(
            "INSERT INTO exam_sessions (id, name, created_at, updated_at) VALUES (1, 'PAS', '2026-12-07', '2026-12-07')"
        )
        conn.executemany(
            """
            INSERT INTO students (id, session_id, grade_level, participant_code, full_name, full_name_norm,
                                  class_name, class_label_raw, sort_order, created_at)
            VALUES (?, 1, 'X', ?, ?, ?, 'X RPL', 'X RPL', ?, '2026-12-07')
            """,
            [(i, str(20260000 + i), name, name.upper(), i) for i, name in enumerate(("Alya", "Nanda", "Putri"), 1)],
        )
        conn.executemany(
            """
            INSERT INTO subjects (id, session_id, grade_level, canonical_key, display_name, sort_order, created_at)
            VALUES (?, 1, 'X', ?, ?, ?, '2026-12-07')
            """,
            [(i, name, name, i) for i, name in enumerate(("INDONESIA", "MATEMATIKA", "INGGRIS", "PKK"), 1)],
        )
        conn.executemany(
            """
            INSERT INTO scores (session_id, student_id, subject_id, status, score_real, updated_at)
            VALUES (1, ?, ?, ?, ?, '2026-12-07')
            """,
            [(1, 1, "TU", None), (1, 3, "SCORED", "80"), (1, 4, "TU", None), (3, 1, "SCORED", "0")],
        )
        conn.execute(
            """
            INSERT INTO conversion_rules (session_id, scope, mode, zero_as_tu, updated_at)
            VALUES (1, 'GLOBAL', 'REAL', 1, '2026-12-07')
            """
        )
        conn.commit()

    base = "/api/sessions/1"
    assert client.get(f"{base}/attendance").json() is None
    content = _attendance_file()
    result = client.post(f"{base}/attendance", files={"file": ("Ketidakhadiran.xlsx", content)})
    assert result.status_code == 200, result.text
    preview = result.json()
    assert preview["counts"] == {"MATCHED": 1, "CBT_ONLY": 1, "FILE_ONLY": 3, "REVIEW": 3}
    selectable = {(row["name"], row["subject"]): row["selection_key"] for row in preview["rows"] if row["selection_key"]}
    assert selectable == {("Alya", "MATEMATIKA"): "1:2", ("Nanda", "MATEMATIKA"): "2:2"}
    assert any(row["reason"].startswith("Kode peserta ditemukan") for row in preview["rows"])
    assert any(row["reason"].startswith("Absen harian") and row["date"] == "2026-12-08" for row in preview["rows"])
    assert any(row["mark"] == "?" and row["status"] == "REVIEW" for row in preview["rows"])
    assert client.get(f"{base}/attendance").json() == preview

    recap = client.get(f"{base}/recap/X").json()["rows"]
    assert [row["tu_count"] for row in recap] == [2, 0, 0]
    assert recap[2]["cells"]["1"]["is_zero_as_tu"]
    apply_path = f"{base}/attendance/apply"
    assert client.post(apply_path, json={"revision": preview["revision"], "selection_keys": ["1:2", "1:3"]}).status_code == 409
    assert "2" not in client.get(f"{base}/recap/X").json()["rows"][0]["cells"]

    request = {"revision": preview["revision"], "selection_keys": ["1:2"]}
    applied = client.post(apply_path, json=request)
    assert applied.status_code == 200, applied.text
    assert applied.json()["applied"] == 1
    assert applied.json()["snapshot_id"] > 0
    assert client.post(apply_path, json=request).status_code == 409
    assert client.get(f"{base}/recap/X?view_mode=REAL").json()["rows"][0]["tu_subjects"] == ["INDONESIA", "MATEMATIKA", "PKK"]
    assert client.get(f"{base}/recap/X").json()["rows"][0]["cells"]["3"]["real_value"] == "80"
    assert client.get(f"{base}/attendance").json()["counts"]["MATCHED"] == 2

    export = client.post(f"{base}/export", json={"export_mode": "BOTH", "grades": ["X"]})
    assert export.status_code == 200
    workbook = load_workbook(BytesIO(export.content), read_only=True)
    assert workbook.sheetnames == ["KELAS X", "KELAS X (REAL)", "Rekap TU", "Sinkronisasi TU"]
    totals = list(workbook["Rekap TU"].values)
    assert totals[1] == ("X", "X RPL", "20260001", "Alya", 3, "INDONESIA, MATEMATIKA, PKK")
    assert totals[3][4] == 0
    comparison = list(workbook["Sinkronisasi TU"].values)
    assert any(row[5] == "MATEMATIKA" and row[8] == "Cocok" and row[10] == "Surat izin" for row in comparison[2:])
    workbook.close()

    invalid = client.post(f"{base}/attendance", files={"file": ("rusak.xlsx", b"not a workbook")})
    assert invalid.status_code == 400
    assert client.get(f"{base}/attendance").json()["revision"] == preview["revision"]
    reupload = client.post(f"{base}/attendance", files={"file": ("Revisi.xlsx", content)})
    assert reupload.status_code == 200 and reupload.json()["revision"] != preview["revision"]
    assert client.get(f"{base}/exports").json()["has_newer_changes"]
    assert client.post(apply_path, json={"revision": preview["revision"], "selection_keys": ["2:2"]}).status_code == 409

    with open_db(db_path) as conn:
        conn.execute("UPDATE exam_sessions SET is_locked = 1 WHERE id = 1")
        conn.commit()
    assert client.get(f"{base}/attendance").status_code == 200
    assert client.post(apply_path, json={"revision": reupload.json()["revision"], "selection_keys": ["2:2"]}).status_code == 423
    assert client.post(f"{base}/attendance", files={"file": ("Revisi.xlsx", content)}).status_code == 423
