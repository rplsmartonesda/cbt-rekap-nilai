"""Creating a recap column by name is grade-scoped and rejects duplicates."""

from fastapi.testclient import TestClient

from app.main import create_app


def test_create_subject_from_recap_rejects_same_grade_duplicate_and_locked_session(tmp_path) -> None:
    client = TestClient(create_app(db_path=tmp_path / "subjects.db", staging_dir=tmp_path / "staging"))
    session_id = client.post("/api/sessions", json={"name": "PAS Ganjil"}).json()["id"]
    url = f"/api/sessions/{session_id}/subjects"

    first = client.post(url, json={"grade_level": "X", "display_name": "  Projek   IPAS  "})
    assert first.status_code == 201, first.text
    assert first.json()["display_name"] == "Projek IPAS"
    assert first.json()["sort_order"] == 1

    duplicate = client.post(url, json={"grade_level": "X", "display_name": "projek ipas"})
    assert duplicate.status_code == 409
    assert len(client.get(url, params={"grade_level": "X"}).json()) == 1

    other_grade = client.post(url, json={"grade_level": "XI", "display_name": "Projek IPAS"})
    assert other_grade.status_code == 201, other_grade.text
    assert client.get(url, params={"grade_level": "XI"}).json()[0]["id"] != first.json()["id"]

    client.post(f"/api/sessions/{session_id}/lock")
    assert client.post(url, json={"grade_level": "X", "display_name": "BARU"}).status_code == 423
