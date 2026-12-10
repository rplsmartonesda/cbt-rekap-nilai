"""Bulk grade rule API keeps one common mode and grade-specific targets."""

from fastapi.testclient import TestClient

from app.main import create_app


def test_bulk_grade_conversion_api_validates_and_respects_lock(tmp_path) -> None:
    client = TestClient(create_app(db_path=tmp_path / "bulk.db", staging_dir=tmp_path / "staging"))
    session_id = client.post("/api/sessions", json={"name": "PAS Ganjil"}).json()["id"]
    url = f"/api/sessions/{session_id}/conversions/grades/bulk"
    payload = {
        "mode": "LINEAR",
        "targets": [
            {"grade_level": "X", "min_target": "80", "max_target": "90"},
            {"grade_level": "XI", "min_target": "84", "max_target": "90"},
            {"grade_level": "XII", "min_target": "86", "max_target": "92", "zero_as_tu": False},
        ],
        "decimal_places": 0,
        "zero_as_tu": True,
    }
    response = client.put(url, json=payload)
    assert response.status_code == 200, response.text
    assert [rule["min_target"] for rule in response.json()] == ["80", "84", "86"]
    assert [rule["mode"] for rule in response.json()] == ["LINEAR"] * 3
    assert [rule["zero_as_tu"] for rule in response.json()] == [True, True, False]

    invalid = {**payload, "targets": [payload["targets"][0]] * 3}
    assert client.put(url, json=invalid).status_code == 400
    assert len(client.get(f"/api/sessions/{session_id}/conversions").json()["rules"]) == 3

    client.post(f"/api/sessions/{session_id}/lock")
    assert client.put(url, json=payload).status_code == 423
