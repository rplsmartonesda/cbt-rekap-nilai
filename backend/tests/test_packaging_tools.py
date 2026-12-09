"""Unit tests for packaging tools (`generate_manifest.py` <-> `updater_service.py`)."""

from __future__ import annotations

import http.server
import sys
import threading
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGING_DIR = REPO_ROOT / "packaging"
if str(PACKAGING_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGING_DIR))

import generate_manifest  # noqa: E402
from app.services.updater_service import (  # noqa: E402
    check_for_updates,
    download_and_verify_installer,
)


def test_generate_manifest_compatible_with_updater_service(tmp_path: Path) -> None:
    installer_path = tmp_path / "Setup-CBT-Rekap-Nilai-0.2.5.exe"
    installer_bytes = b"MZ-INNO-TEST-PAYLOAD" * 512
    installer_path.write_bytes(installer_bytes)

    manifest_out = tmp_path / "latest.json"

    # Spin up local loopback server to serve the generated latest.json & installer
    routes: dict[str, tuple[bytes, str]] = {}

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            item = routes.get(self.path)
            if item is None:
                self.send_response(404)
                self.end_headers()
                return
            data, ctype = item
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):  # noqa: A002
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        dl_url = f"http://127.0.0.1:{port}/{installer_path.name}"
        generated = generate_manifest.write_manifest(
            installer_path=installer_path,
            version="v0.2.5",
            download_url=dl_url,
            release_notes="Perbaikan ekspor & auto-heal",
            output_path=manifest_out,
        )
        assert generated["version"] == "0.2.5"
        assert generated["installer_name"] == "Setup-CBT-Rekap-Nilai-0.2.5.exe"
        assert len(generated["sha256"]) == 64

        routes["/latest.json"] = (manifest_out.read_bytes(), "application/json")
        routes[f"/{installer_path.name}"] = (installer_bytes, "application/octet-stream")

        # Verify updater_service reads Windows-only latest.json cleanly across any host OS
        check = check_for_updates(
            f"http://127.0.0.1:{port}/latest.json",
            current_version="0.1.0",
            platform_name="windows",
        )
        assert check["configured"] is True
        assert check["offline"] is False
        assert check["update_available"] is True
        assert check["latest_version"] == "0.2.5"
        assert check["sha256"] == generated["sha256"]

        # Verify download_and_verify_installer passes SHA-256 verification
        dl_dir = tmp_path / "verified_dl"
        verified = download_and_verify_installer(
            download_url=check["download_url"],
            expected_sha256=check["sha256"],
            installer_name=check["installer_name"],
            dest_dir=dl_dir,
        )
        assert verified.is_file()
        assert verified.read_bytes() == installer_bytes
    finally:
        server.shutdown()
        server.server_close()


def test_generate_multi_platform_manifest_windows_and_macos(tmp_path: Path) -> None:
    win_path = tmp_path / "Setup-CBT-Rekap-Nilai-0.3.0.exe"
    mac_path = tmp_path / "CBT-Rekap-Nilai-0.3.0-macos-arm64.dmg"
    win_bytes = b"MZ-WINDOWS-SETUP" * 256
    mac_bytes = b"UDIF-MACOS-DMG-PAYLOAD" * 256
    win_path.write_bytes(win_bytes)
    mac_path.write_bytes(mac_bytes)

    manifest_out = tmp_path / "latest.json"
    routes: dict[str, tuple[bytes, str]] = {}

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            item = routes.get(self.path)
            if item is None:
                self.send_response(404)
                self.end_headers()
                return
            data, ctype = item
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):  # noqa: A002
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        win_url = f"http://127.0.0.1:{port}/{win_path.name}"
        mac_url = f"http://127.0.0.1:{port}/{mac_path.name}"

        manifest = generate_manifest.write_manifest(
            installer_path=win_path,
            version="0.3.0",
            download_url=win_url,
            macos_installer_path=mac_path,
            macos_download_url=mac_url,
            release_notes="Rilis lintas OS Windows + macOS",
            output_path=manifest_out,
        )

        # Top-level backward-compatible Windows fields + platforms map
        assert manifest["installer_name"] == win_path.name
        assert manifest["platforms"]["windows"]["install_mode"] == "windows_installer"
        assert manifest["platforms"]["macos"]["installer_name"] == mac_path.name
        assert manifest["platforms"]["macos"]["install_mode"] == "macos_dmg"

        routes["/latest.json"] = (manifest_out.read_bytes(), "application/json")
        routes[f"/{win_path.name}"] = (win_bytes, "application/octet-stream")
        routes[f"/{mac_path.name}"] = (mac_bytes, "application/octet-stream")

        # Check Windows platform resolution
        win_chk = check_for_updates(
            f"http://127.0.0.1:{port}/latest.json",
            current_version="0.1.0",
            platform_name="windows",
        )
        assert win_chk["update_available"] is True
        assert win_chk["platform"] == "windows"
        assert win_chk["install_mode"] == "windows_installer"
        assert win_chk["installer_name"] == win_path.name
        assert win_chk["sha256"] == manifest["platforms"]["windows"]["sha256"]

        # Check macOS platform resolution + DMG SHA-256 download verification
        mac_chk = check_for_updates(
            f"http://127.0.0.1:{port}/latest.json",
            current_version="0.1.0",
            platform_name="darwin",
        )
        assert mac_chk["update_available"] is True
        assert mac_chk["platform"] == "macos"
        assert mac_chk["install_mode"] == "macos_dmg"
        assert mac_chk["installer_name"] == mac_path.name
        assert mac_chk["sha256"] == manifest["platforms"]["macos"]["sha256"]

        verified_dmg = download_and_verify_installer(
            download_url=mac_chk["download_url"],
            expected_sha256=mac_chk["sha256"],
            installer_name=mac_chk["installer_name"],
            dest_dir=tmp_path / "dl_mac",
        )
        assert verified_dmg.is_file()
        assert verified_dmg.read_bytes() == mac_bytes
    finally:
        server.shutdown()
        server.server_close()
