"""Offline-safe multi-platform in-app auto-updater using Python stdlib (`urllib.request`, `hashlib`)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from app.config import APP_VERSION, get_update_manifest_url

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_SEMVER_CORE_RE = re.compile(r"^\s*[vV]?\.?(\d+(?:\.\d+)*)")
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.(?:exe|dmg)$", re.IGNORECASE)
_CHUNK_SIZE = 64 * 1024  # 64 KiB


def detect_platform(platform_override: str | None = None) -> str:
    """Return normalized platform key: 'windows', 'macos', or 'other'."""
    raw = (platform_override or sys.platform).strip().lower()
    if raw in ("win32", "windows"):
        return "windows"
    if raw in ("darwin", "macos", "osx"):
        return "macos"
    return "other"


def _default_install_mode(plat: str) -> str:
    if plat == "windows":
        return "windows_installer"
    if plat == "macos":
        return "macos_dmg"
    return "download_only"


def parse_semver(version: str) -> tuple[int, ...]:
    """Parse a semantic version string (e.g. 'v0.2.0' or '1.4.2-rc1') into a numeric tuple."""
    if not isinstance(version, str) or not version.strip():
        raise ValueError(f"Format versi tidak valid: {version!r}")
    match = _SEMVER_CORE_RE.match(version)
    if not match:
        raise ValueError(f"Format versi tidak valid: {version!r}")
    parts = [int(p) for p in match.group(1).split(".")]
    # Normalize to at least 3 parts so '0.2' compares equal to '0.2.0'
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _open_url(req: urllib.request.Request, timeout: float):
    """Open URL with system proxy for external hosts, bypassing proxy for loopback."""
    parsed = urlparse(req.full_url)
    if parsed.hostname in ("127.0.0.1", "localhost"):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def _validate_download_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme == "https" and parsed.netloc:
        return cleaned
    # Allow loopback http strictly for local automated testing
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost"):
        return cleaned
    raise ValueError("URL unduhan pembaruan harus menggunakan HTTPS yang valid.")


def _validate_installer_name(installer_name: str) -> str:
    cleaned = installer_name.strip()
    if (
        not cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or ".." in cleaned
        or Path(cleaned).name != cleaned
        or not _SAFE_FILENAME_RE.match(cleaned)
    ):
        raise ValueError(
            f"Nama file installer tidak valid atau tidak aman: {installer_name!r}"
        )
    return cleaned


def check_for_updates(
    manifest_url: str | None = None,
    *,
    current_version: str = APP_VERSION,
    timeout: float = 2.5,
    platform_name: str | None = None,
) -> dict[str, Any]:
    """Check GitHub Releases `latest.json` without blocking offline operation."""
    plat = detect_platform(platform_name)
    default_mode = _default_install_mode(plat)

    resolved_url = (
        manifest_url.strip() if manifest_url is not None else get_update_manifest_url()
    )
    if not resolved_url:
        return {
            "configured": False,
            "offline": False,
            "update_available": False,
            "status": "unconfigured",
            "http_status": None,
            "platform": plat,
            "install_mode": default_mode,
            "current_version": current_version,
            "latest_version": None,
            "published_at": None,
            "installer_name": None,
            "download_url": None,
            "sha256": None,
            "release_notes": None,
            "message": "Sumber pembaruan belum dikonfigurasi (mode offline penuh).",
        }

    req = urllib.request.Request(
        resolved_url,
        headers={
            "User-Agent": f"CBTRekapNilai/{current_version}",
            "Accept": "application/json",
        },
    )

    try:
        with _open_url(req, timeout=timeout) as resp:
            raw_bytes = resp.read(256 * 1024)  # cap manifest at 256 KiB
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        if code == 404:
            return {
                "configured": True,
                "offline": False,
                "update_available": False,
                "status": "no_release",
                "http_status": 404,
                "platform": plat,
                "install_mode": default_mode,
                "current_version": current_version,
                "latest_version": None,
                "published_at": None,
                "installer_name": None,
                "download_url": None,
                "sha256": None,
                "release_notes": None,
                "message": (
                    "Terhubung ke server, tetapi belum ada rilis publik (latest.json) "
                    "yang terbit di GitHub Releases (HTTP 404)."
                ),
            }
        return {
            "configured": True,
            "offline": False,
            "update_available": False,
            "status": "http_error",
            "http_status": code,
            "platform": plat,
            "install_mode": default_mode,
            "current_version": current_version,
            "latest_version": None,
            "published_at": None,
            "installer_name": None,
            "download_url": None,
            "sha256": None,
            "release_notes": None,
            "message": f"Server rilis merespons galat HTTP {code}. Silakan coba lagi beberapa saat.",
        }
    except (urllib.error.URLError, TimeoutError, OSError):
        return {
            "configured": True,
            "offline": True,
            "update_available": False,
            "status": "offline",
            "http_status": None,
            "platform": plat,
            "install_mode": default_mode,
            "current_version": current_version,
            "latest_version": None,
            "published_at": None,
            "installer_name": None,
            "download_url": None,
            "sha256": None,
            "release_notes": None,
            "message": "Mode offline atau jaringan tidak dapat menjangkau server rilis.",
        }

    try:
        manifest = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("Struktur manifest harus berupa objek JSON.")
        remote_version = str(manifest["version"]).strip()
        remote_tuple = parse_semver(remote_version)
        current_tuple = parse_semver(current_version)
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, ValueError, TypeError):
        return {
            "configured": True,
            "offline": False,
            "update_available": False,
            "status": "invalid_manifest",
            "http_status": None,
            "platform": plat,
            "install_mode": default_mode,
            "current_version": current_version,
            "latest_version": None,
            "published_at": None,
            "installer_name": None,
            "download_url": None,
            "sha256": None,
            "release_notes": None,
            "message": "File manifest pembaruan (latest.json) tidak valid.",
        }

    platforms_map = manifest.get("platforms") if isinstance(manifest.get("platforms"), dict) else {}
    plat_entry = platforms_map.get(plat) if isinstance(platforms_map.get(plat), dict) else None

    if plat_entry is not None:
        installer_name = plat_entry.get("installer_name")
        download_url = plat_entry.get("download_url")
        sha256 = plat_entry.get("sha256")
        install_mode = plat_entry.get("install_mode") or default_mode
    elif plat == "windows":
        # Backward-compatible fallback to top-level Windows installer fields
        installer_name = manifest.get("installer_name")
        download_url = manifest.get("download_url")
        sha256 = manifest.get("sha256")
        install_mode = "windows_installer"
    else:
        installer_name = None
        download_url = None
        sha256 = None
        install_mode = default_mode

    clean_remote = remote_version.lstrip("vV")
    has_asset = bool(installer_name and download_url and sha256)
    is_newer = remote_tuple > current_tuple
    update_available = is_newer and has_asset

    if update_available:
        status = "update_available"
        message = f"Versi baru v{clean_remote} tersedia."
    elif is_newer and not has_asset:
        status = "platform_unavailable"
        label = "macOS" if plat == "macos" else plat
        message = f"Rilis v{clean_remote} belum menyediakan paket untuk platform {label}."
    else:
        status = "up_to_date"
        message = "Aplikasi sudah menggunakan versi terbaru."

    return {
        "configured": True,
        "offline": False,
        "update_available": update_available,
        "status": status,
        "http_status": 200,
        "platform": plat,
        "install_mode": install_mode,
        "current_version": current_version,
        "latest_version": clean_remote,
        "published_at": manifest.get("published_at"),
        "installer_name": installer_name,
        "download_url": download_url,
        "sha256": sha256,
        "release_notes": manifest.get("release_notes") or "",
        "message": message,
    }


def download_and_verify_installer(
    download_url: str,
    expected_sha256: str,
    installer_name: str,
    *,
    dest_dir: Path | None = None,
    timeout: float = 60.0,
) -> Path:
    """Stream installer (.exe or .dmg) to local temp directory and verify exact SHA-256 digest."""
    safe_url = _validate_download_url(download_url)
    safe_name = _validate_installer_name(installer_name)
    cleaned_sha = expected_sha256.strip().lower()
    if not _SHA256_RE.match(cleaned_sha):
        raise ValueError("Format SHA-256 tidak valid (harus 64 karakter heksadesimal).")

    target_dir = (
        Path(dest_dir)
        if dest_dir is not None
        else Path(tempfile.gettempdir()) / "cbt-rekap-nilai-update"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = (target_dir / safe_name).resolve()
    try:
        target_path.relative_to(target_dir.resolve())
    except ValueError as exc:
        raise ValueError("Path tujuan installer tidak valid.") from exc

    req = urllib.request.Request(
        safe_url,
        headers={"User-Agent": f"CBTRekapNilai/{APP_VERSION}"},
    )
    hasher = hashlib.sha256()

    try:
        with _open_url(req, timeout=timeout) as resp, target_path.open("wb") as fh:
            while True:
                chunk = resp.read(_CHUNK_SIZE)
                if not chunk:
                    break
                hasher.update(chunk)
                fh.write(chunk)
    except Exception as exc:
        target_path.unlink(missing_ok=True)
        raise ValueError(f"Gagal mengunduh installer pembaruan: {exc}") from exc

    actual_sha = hasher.hexdigest().lower()
    if actual_sha != cleaned_sha:
        target_path.unlink(missing_ok=True)
        raise ValueError(
            "Verifikasi integritas SHA-256 gagal. File unduhan telah dihapus demi keamanan."
        )

    return target_path


def launch_installer_and_exit(
    installer_path: Path,
    shutdown_callback: Callable[[], None] | None = None,
    *,
    install_mode: str | None = None,
) -> None:
    """Launch the verified platform installer (Inno Setup on Windows, mount DMG on macOS)."""
    if not installer_path.is_file():
        raise FileNotFoundError(f"File installer tidak ditemukan: {installer_path}")

    effective_mode = install_mode or (
        "macos_dmg"
        if sys.platform == "darwin" or installer_path.suffix.lower() == ".dmg"
        else "windows_installer"
    )

    if effective_mode == "macos_dmg" or sys.platform == "darwin":
        subprocess.Popen(["open", str(installer_path)], close_fds=True)
        return

    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )

    subprocess.Popen(
        [
            str(installer_path),
            "/SILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            "/RESTARTAPPLICATIONS",
        ],
        close_fds=True,
        creationflags=creationflags,
    )

    if shutdown_callback is not None:
        shutdown_callback()
