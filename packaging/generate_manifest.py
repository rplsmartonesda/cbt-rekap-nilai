"""Generate multi-platform `latest.json` release manifest with SHA-256 checksums."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_CHUNK_SIZE = 64 * 1024


def compute_sha256(file_path: Path) -> str:
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        while True:
            chunk = fh.read(_CHUNK_SIZE)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest().lower()


def build_manifest(
    *,
    installer_path: Path,
    version: str,
    download_url: str,
    release_notes: str = "",
    published_at: str | None = None,
    macos_installer_path: Path | None = None,
    macos_download_url: str | None = None,
) -> dict[str, Any]:
    if not installer_path.is_file():
        raise FileNotFoundError(f"File installer Windows tidak ditemukan: {installer_path}")

    clean_version = version.strip().lstrip("vV")
    if not clean_version:
        raise ValueError("Versi tidak boleh kosong.")
    if not download_url.strip():
        raise ValueError("download_url tidak boleh kosong.")

    win_sha = compute_sha256(installer_path)
    win_url = download_url.strip()

    platforms: dict[str, dict[str, str]] = {
        "windows": {
            "installer_name": installer_path.name,
            "download_url": win_url,
            "sha256": win_sha,
            "install_mode": "windows_installer",
        }
    }

    if macos_installer_path is not None:
        if not macos_installer_path.is_file():
            raise FileNotFoundError(
                f"File installer macOS (.dmg) tidak ditemukan: {macos_installer_path}"
            )
        if not macos_download_url or not macos_download_url.strip():
            raise ValueError(
                "macos_download_url wajib diisi jika macos_installer_path diberikan."
            )
        platforms["macos"] = {
            "installer_name": macos_installer_path.name,
            "download_url": macos_download_url.strip(),
            "sha256": compute_sha256(macos_installer_path),
            "install_mode": "macos_dmg",
        }

    ts = published_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "version": clean_version,
        "published_at": ts,
        # Top-level Windows fields retained for full backward compatibility
        "installer_name": installer_path.name,
        "download_url": win_url,
        "sha256": win_sha,
        "release_notes": release_notes.strip(),
        "platforms": platforms,
    }


def write_manifest(
    *,
    installer_path: Path,
    version: str,
    download_url: str,
    output_path: Path,
    release_notes: str = "",
    published_at: str | None = None,
    macos_installer_path: Path | None = None,
    macos_download_url: str | None = None,
) -> dict[str, Any]:
    manifest = build_manifest(
        installer_path=installer_path,
        version=version,
        download_url=download_url,
        release_notes=release_notes,
        published_at=published_at,
        macos_installer_path=macos_installer_path,
        macos_download_url=macos_download_url,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Buat file latest.json multi-platform dengan checksum SHA-256 untuk auto-updater CBT Rekap Nilai."
    )
    parser.add_argument("--installer", type=Path, required=True, help="Path file installer Windows .exe")
    parser.add_argument("--version", type=str, required=True, help="Versi rilis (mis. 0.1.0)")
    parser.add_argument("--download-url", type=str, required=True, help="URL unduhan langsung installer Windows")
    parser.add_argument("--macos-installer", type=Path, default=None, help="Path file installer macOS .dmg (opsional)")
    parser.add_argument("--macos-download-url", type=str, default=None, help="URL unduhan langsung installer macOS .dmg")
    parser.add_argument("--release-notes", type=str, default="", help="Catatan rilis singkat")
    parser.add_argument("--release-notes-file", type=Path, default=None, help="File teks catatan rilis")
    parser.add_argument("--output", type=Path, default=Path("latest.json"), help="Path output latest.json")
    args = parser.parse_args(argv)

    notes = args.release_notes
    if args.release_notes_file is not None and args.release_notes_file.is_file():
        notes = args.release_notes_file.read_text(encoding="utf-8")

    manifest = write_manifest(
        installer_path=args.installer,
        version=args.version,
        download_url=args.download_url,
        output_path=args.output,
        release_notes=notes,
        macos_installer_path=args.macos_installer,
        macos_download_url=args.macos_download_url,
    )
    print(f"Manifest berhasil dibuat: {args.output}")
    print(f"  version        : {manifest['version']}")
    print(f"  windows        : {manifest['installer_name']} ({manifest['sha256']})")
    if "macos" in manifest.get("platforms", {}):
        mac = manifest["platforms"]["macos"]
        print(f"  macos          : {mac['installer_name']} ({mac['sha256']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
