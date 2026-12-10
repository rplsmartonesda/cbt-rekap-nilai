"""Unit & integration tests for In-App Auto-Updater, frozen path resolution, and desktop helpers."""

from __future__ import annotations

import hashlib
import http.server
import json
import sys
import threading
import urllib.error
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import create_app
from app.services import updater_service
from app.services.updater_service import (
    check_for_updates,
    download_and_verify_installer,
    parse_semver,
)
import run_desktop


def _start_local_http_server(routes: dict[str, tuple[int, bytes, str]]):
    """Spin up a tiny loopback HTTP server for deterministic offline tests."""

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            entry = routes.get(self.path)
            if entry is None:
                self.send_response(404)
                self.end_headers()
                return
            status, payload, ctype = entry
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):  # noqa: A002
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def test_parse_semver_variants() -> None:
    assert parse_semver("0.1.0") == (0, 1, 0)
    assert parse_semver("v0.2.0") == (0, 2, 0)
    assert parse_semver("v.0.1.1") == (0, 1, 1)
    assert parse_semver("V1.10.3") == (1, 10, 3)
    assert parse_semver("1.2") == (1, 2, 0)
    assert parse_semver("0.2.0-beta.1") == (0, 2, 0)
    assert parse_semver("v0.2.0") > parse_semver("0.1.9")
    assert parse_semver("1.0.0") > parse_semver("0.9.9")
    with pytest.raises(ValueError):
        parse_semver("invalid")


def test_check_for_updates_unconfigured_and_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CBT_REKAP_UPDATE_MANIFEST_URL", raising=False)
    monkeypatch.delenv("CBT_REKAP_GITHUB_REPO", raising=False)
    monkeypatch.setattr(config, "DEFAULT_GITHUB_REPO", "")
    monkeypatch.setattr(config, "UPDATE_MANIFEST_URL", "")

    res_unconf = check_for_updates()
    assert res_unconf["configured"] is False
    assert res_unconf["offline"] is False
    assert res_unconf["update_available"] is False
    assert res_unconf["status"] == "unconfigured"
    assert res_unconf["http_status"] is None
    assert res_unconf["current_version"] == config.APP_VERSION

    # Simulate offline / DNS / timeout gracefully
    def _raise_url_error(*args, **kwargs):
        raise urllib.error.URLError("No internet connection")

    monkeypatch.setattr(updater_service.urllib.request, "urlopen", _raise_url_error)
    res_off = check_for_updates("https://example.invalid/latest.json")
    assert res_off["configured"] is True
    assert res_off["offline"] is True
    assert res_off["update_available"] is False
    assert res_off["status"] == "offline"
    assert res_off["http_status"] is None


def test_check_for_updates_distinguishes_404_500_invalid_json_and_offline() -> None:
    import socket

    routes: dict[str, tuple[int, bytes, str]] = {
        "/missing.json": (404, b"Not Found", "text/plain"),
        "/error500.json": (500, b"Internal Server Error", "text/plain"),
        "/broken.json": (200, b"{not valid json!!!", "application/json"),
        "/not_obj.json": (200, b"[1, 2, 3]", "application/json"),
    }
    server, port = _start_local_http_server(routes)
    try:
        # 1. HTTP 404 -> no_release, NOT offline
        r404 = check_for_updates(f"http://127.0.0.1:{port}/missing.json", platform_name="windows")
        assert r404["configured"] is True
        assert r404["offline"] is False
        assert r404["update_available"] is False
        assert r404["status"] == "no_release"
        assert r404["http_status"] == 404
        assert "404" in r404["message"]

        # 2. HTTP 500 -> http_error, NOT offline
        r500 = check_for_updates(f"http://127.0.0.1:{port}/error500.json", platform_name="windows")
        assert r500["configured"] is True
        assert r500["offline"] is False
        assert r500["update_available"] is False
        assert r500["status"] == "http_error"
        assert r500["http_status"] == 500
        assert "500" in r500["message"]

        # 3. Corrupted / non-object JSON -> invalid_manifest, NOT offline
        r_bad = check_for_updates(f"http://127.0.0.1:{port}/broken.json", platform_name="windows")
        assert r_bad["configured"] is True
        assert r_bad["offline"] is False
        assert r_bad["update_available"] is False
        assert r_bad["status"] == "invalid_manifest"
        assert r_bad["http_status"] is None

        r_arr = check_for_updates(f"http://127.0.0.1:{port}/not_obj.json", platform_name="windows")
        assert r_arr["status"] == "invalid_manifest"
        assert r_arr["offline"] is False
    finally:
        server.shutdown()
        server.server_close()

    # 4. Closed / unreachable port -> truly offline
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        closed_port = s.getsockname()[1]

    r_off = check_for_updates(
        f"http://127.0.0.1:{closed_port}/latest.json",
        timeout=1.5,
        platform_name="windows",
    )
    assert r_off["configured"] is True
    assert r_off["offline"] is True
    assert r_off["update_available"] is False
    assert r_off["status"] == "offline"
    assert r_off["http_status"] is None


def test_check_and_download_verify_installer_end_to_end(tmp_path: Path) -> None:
    fake_exe_bytes = b"MZ" + b"FAKE-INNO-SETUP-INSTALLER" * 2048
    valid_sha = hashlib.sha256(fake_exe_bytes).hexdigest()
    wrong_sha = "0" * 64

    manifest_new = {
        "version": "99.2.0",
        "published_at": "2026-12-15T08:00:00Z",
        "installer_name": "Setup-CBT-Rekap-Nilai-99.2.0.exe",
        "download_url": "",  # populated once port is known
        "sha256": valid_sha,
        "release_notes": "- Perbaikan performa export\n- Peningkatan auto-heal",
    }
    manifest_same = {**manifest_new, "version": config.APP_VERSION}

    routes: dict[str, tuple[int, bytes, str]] = {}
    server, port = _start_local_http_server(routes)
    try:
        dl_url = f"http://127.0.0.1:{port}/Setup-CBT-Rekap-Nilai-99.2.0.exe"
        manifest_new["download_url"] = dl_url
        manifest_same["download_url"] = dl_url

        routes["/latest.json"] = (200, json.dumps(manifest_new).encode("utf-8"), "application/json")
        routes["/same.json"] = (200, json.dumps(manifest_same).encode("utf-8"), "application/json")
        routes["/Setup-CBT-Rekap-Nilai-99.2.0.exe"] = (200, fake_exe_bytes, "application/octet-stream")

        # 1. No update when remote == current
        res_same = check_for_updates(
            f"http://127.0.0.1:{port}/same.json",
            platform_name="windows",
        )
        assert res_same["configured"] is True
        assert res_same["offline"] is False
        assert res_same["status"] == "up_to_date", res_same
        assert res_same["update_available"] is False

        # 2. Update available when remote > current
        res_new = check_for_updates(
            f"http://127.0.0.1:{port}/latest.json",
            platform_name="windows",
        )
        assert res_new["status"] == "update_available", res_new
        assert res_new["update_available"] is True
        assert res_new["latest_version"] == "99.2.0"
        assert res_new["sha256"] == valid_sha

        # 3. Download + SHA-256 match succeeds
        dest_dir = tmp_path / "dl"
        out_path = download_and_verify_installer(
            dl_url, valid_sha.upper(), "Setup-CBT-Rekap-Nilai-99.2.0.exe", dest_dir=dest_dir
        )
        assert out_path.is_file()
        assert out_path.read_bytes() == fake_exe_bytes

        # 4. Download + SHA-256 mismatch raises ValueError and deletes file!
        bad_dir = tmp_path / "dl_bad"
        with pytest.raises(ValueError, match="SHA-256"):
            download_and_verify_installer(
                dl_url, wrong_sha, "Setup-CBT-Rekap-Nilai-99.2.0.exe", dest_dir=bad_dir
            )
        assert not (bad_dir / "Setup-CBT-Rekap-Nilai-99.2.0.exe").exists()

        # 5. Path traversal filename rejected
        with pytest.raises(ValueError):
            download_and_verify_installer(dl_url, valid_sha, "../evil.exe", dest_dir=bad_dir)
    finally:
        server.shutdown()
        server.server_close()


def test_updates_api_endpoints_via_testclient(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Patch only internal platform detection (never global sys.platform, which breaks macOS ssl.py)
    monkeypatch.setattr(updater_service, "detect_platform", lambda platform_override=None: "windows")
    fake_exe_bytes = b"MZ-INSTALLER-PAYLOAD" * 100
    valid_sha = hashlib.sha256(fake_exe_bytes).hexdigest()
    routes: dict[str, tuple[int, bytes, str]] = {}
    server, port = _start_local_http_server(routes)

    try:
        dl_url = f"http://127.0.0.1:{port}/Setup-Test.exe"
        manifest = {
            "version": "99.3.0",
            "published_at": "2026-12-20T08:00:00Z",
            "installer_name": "Setup-Test.exe",
            "download_url": dl_url,
            "sha256": valid_sha,
            "release_notes": "Rilis uji API",
        }
        routes["/latest.json"] = (200, json.dumps(manifest).encode("utf-8"), "application/json")
        routes["/Setup-Test.exe"] = (200, fake_exe_bytes, "application/octet-stream")

        monkeypatch.setenv("CBT_REKAP_UPDATE_MANIFEST_URL", f"http://127.0.0.1:{port}/latest.json")
        app = create_app(db_path=tmp_path / "upd.db", staging_dir=tmp_path / "staging")
        client = TestClient(app)

        r_chk = client.get("/api/system/updates/check")
        assert r_chk.status_code == 200
        chk_body = r_chk.json()
        assert chk_body["status"] == "update_available", chk_body
        assert chk_body["update_available"] is True
        assert chk_body["latest_version"] == "99.3.0"

        # Install endpoint verifies SHA-256 and does NOT launch .exe in TestClient mode
        r_inst = client.post(
            "/api/system/updates/install",
            json={
                "download_url": dl_url,
                "sha256": valid_sha,
                "installer_name": "Setup-Test.exe",
            },
        )
        assert r_inst.status_code == 200
        body = r_inst.json()
        assert body["verified"] is True
        assert body["launched"] is False
        Path(body["installer_path"]).unlink(missing_ok=True)
    finally:
        server.shutdown()
        server.server_close()


def test_frozen_static_dir_and_github_repo_manifest_url(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # 1. Dev mode static_dir
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert config.get_static_dir().name == "static"

    # 2. Frozen mode with sys._MEIPASS/static existing
    meipass_dir = tmp_path / "meipass"
    (meipass_dir / "static").mkdir(parents=True)
    exe_dir = tmp_path / "exe_dir"
    exe_dir.mkdir(parents=True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass_dir), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "CBTRekapNilai.exe"), raising=False)
    assert config.get_static_dir() == meipass_dir / "static"

    # 3. Frozen mode fallback to sys.executable parent / static when _MEIPASS/static absent
    (meipass_dir / "static").rmdir()
    assert config.get_static_dir() == exe_dir / "static"

    # 3b. Frozen macOS .app bundle fallback: Contents/MacOS/<bin> -> Contents/Resources/static
    mac_bundle_macos = tmp_path / "CBT Rekap Nilai.app" / "Contents" / "MacOS"
    mac_bundle_res_static = tmp_path / "CBT Rekap Nilai.app" / "Contents" / "Resources" / "static"
    mac_bundle_macos.mkdir(parents=True)
    mac_bundle_res_static.mkdir(parents=True)
    monkeypatch.setattr(sys, "executable", str(mac_bundle_macos / "CBTRekapNilai"), raising=False)
    assert config.get_static_dir() == mac_bundle_res_static

    # 4. GitHub repo fallback URL builder
    monkeypatch.delenv("CBT_REKAP_UPDATE_MANIFEST_URL", raising=False)
    monkeypatch.setattr(config, "UPDATE_MANIFEST_URL", "")
    monkeypatch.setenv("CBT_REKAP_GITHUB_REPO", "smk-antartika/cbt-rekap-nilai")
    assert (
        config.get_update_manifest_url()
        == "https://github.com/smk-antartika/cbt-rekap-nilai/releases/latest/download/latest.json"
    )


def test_default_release_source_is_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CBT_REKAP_UPDATE_MANIFEST_URL", raising=False)
    monkeypatch.delenv("CBT_REKAP_GITHUB_REPO", raising=False)
    assert config.get_update_manifest_url().endswith(
        "/rplsmartonesda/cbt-rekap-nilai/releases/latest/download/latest.json"
    )


def test_cross_platform_get_data_dir_simulation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("CBT_REKAP_DATA_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    fake_home = tmp_path / "home"
    fake_localappdata = tmp_path / "LocalAppData"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    # Windows frozen -> %LOCALAPPDATA%\cbt-rekap-nilai
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(fake_localappdata))
    win_dir = config.get_data_dir()
    assert win_dir == fake_localappdata / config.APP_SLUG
    assert win_dir.is_dir()

    # macOS frozen -> ~/Library/Application Support/cbt-rekap-nilai
    monkeypatch.setattr(sys, "platform", "darwin")
    mac_dir = config.get_data_dir()
    assert mac_dir == fake_home / "Library" / "Application Support" / config.APP_SLUG
    assert mac_dir.is_dir()

    # Linux/POSIX frozen -> ~/.local/share/cbt-rekap-nilai
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    linux_dir = config.get_data_dir()
    assert linux_dir == fake_home / ".local" / "share" / config.APP_SLUG
    assert linux_dir.is_dir()


def test_verify_frozen_cli_mode_succeeds(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    static_dir = tmp_path / "static"
    static_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text("<!doctype html><html><body>OK</body></html>", encoding="utf-8")

    data_dir = tmp_path / "data"
    monkeypatch.setenv("CBT_REKAP_DATA_DIR", str(data_dir))
    monkeypatch.setattr(run_desktop, "get_static_dir", lambda: static_dir)
    # Simulate PyInstaller console=False windowed mode where stdout/stderr are None
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    rc = run_desktop.main(["--verify-frozen"])
    assert rc == 0
    assert (data_dir / config.DB_FILENAME).is_file()


def test_desktop_js_api_helpers(tmp_path: Path) -> None:
    api = run_desktop.DesktopJsApi()
    info = api.get_desktop_info()
    assert info["desktop"] is True
    assert info["app_version"] == config.APP_VERSION
    assert info["platform"] == sys.platform

    class _DummyWindow:
        def create_file_dialog(self, *args, **kwargs):
            return str(tmp_path / "rekap_tanpa_ext")

    api.bind_window(_DummyWindow())
    saved = api.save_xlsx_dialog("default.xlsx")
    assert saved is not None and saved.endswith(".xlsx")
    assert api.reveal_file(str(tmp_path / "tidak_ada.xlsx")) is False


def test_reveal_file_windows_handles_spaces_without_quoting_select(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    spaced_file = tmp_path / "DAFTAR NILAI PAS GANJIL 2627.xlsx"
    spaced_file.write_bytes(b"PK-DUMMY-XLSX")

    launched: list[object] = []

    class _FakeWindll:
        @property
        def ole32(self):
            raise OSError("Force fallback to explorer.exe CLI for deterministic test")

    monkeypatch.setattr(run_desktop.ctypes, "windll", _FakeWindll(), raising=False)
    monkeypatch.setattr(run_desktop.subprocess, "Popen", lambda cmd, **kw: launched.append(cmd))
    monkeypatch.setattr(sys, "platform", "win32")

    api = run_desktop.DesktopJsApi()
    assert api.reveal_file(str(spaced_file)) is True
    assert len(launched) == 1
    cmd = launched[0]
    assert isinstance(cmd, str)
    # `/select,` MUST remain unquoted, with only the full file path inside double quotes
    assert cmd.startswith('explorer.exe /select,"')
    assert cmd.endswith('.xlsx"')
    assert str(spaced_file.resolve()) in cmd
