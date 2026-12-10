"""In-app auto-updater REST API endpoints (Windows Inno Setup & macOS DMG)."""

from __future__ import annotations

import sys
import threading
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.services.updater_service import (
    check_for_updates,
    detect_platform,
    download_and_verify_installer,
    launch_installer_and_exit,
)

router = APIRouter(prefix="/api/system/updates", tags=["updates"])


class UpdateInstallRequest(BaseModel):
    download_url: str = Field(..., min_length=1)
    sha256: str = Field(..., min_length=64, max_length=64)
    installer_name: str = Field(..., min_length=5, max_length=160)
    install_mode: str | None = None
    dry_run: bool = False


@router.get("/check")
def check_updates_endpoint() -> dict[str, Any]:
    return check_for_updates()


@router.post("/install")
def install_update_endpoint(
    body: UpdateInstallRequest,
    request: Request,
) -> dict[str, Any]:
    if bool(getattr(request.state, "is_lan_client", False)):
        raise HTTPException(
            status_code=403,
            detail="Instalasi pembaruan hanya dapat dijalankan langsung dari komputer server.",
        )

    installer_path = download_and_verify_installer(
        download_url=body.download_url,
        expected_sha256=body.sha256,
        installer_name=body.installer_name,
    )

    allow_launch = bool(getattr(request.app.state, "allow_installer_launch", False))
    shutdown_cb = getattr(request.app.state, "desktop_shutdown_cb", None)
    plat = detect_platform()
    effective_mode = body.install_mode or (
        "macos_dmg"
        if plat == "macos" or installer_path.suffix.lower() == ".dmg"
        else "windows_installer"
    )

    if allow_launch and not body.dry_run:
        if sys.platform == "win32" and effective_mode == "windows_installer":
            # Defer launching slightly so this HTTP 200 response completes cleanly first
            timer = threading.Timer(
                0.6,
                launch_installer_and_exit,
                args=(installer_path, shutdown_cb),
                kwargs={"install_mode": "windows_installer"},
            )
            timer.daemon = True
            timer.start()
            return {
                "verified": True,
                "launched": True,
                "install_mode": "windows_installer",
                "installer_path": str(installer_path),
                "message": "Installer terverifikasi (SHA-256 cocok). Aplikasi akan menutup untuk memasang pembaruan.",
            }

        if sys.platform == "darwin" and effective_mode == "macos_dmg":
            timer = threading.Timer(
                0.3,
                launch_installer_and_exit,
                args=(installer_path, None),
                kwargs={"install_mode": "macos_dmg"},
            )
            timer.daemon = True
            timer.start()
            return {
                "verified": True,
                "launched": True,
                "install_mode": "macos_dmg",
                "installer_path": str(installer_path),
                "message": (
                    "File DMG terverifikasi (SHA-256 cocok) dan sedang dibuka. "
                    "Seret CBT Rekap Nilai ke folder Applications; database nilai Anda tetap aman."
                ),
            }

    return {
        "verified": True,
        "launched": False,
        "install_mode": effective_mode,
        "installer_path": str(installer_path),
        "message": "Installer berhasil diunduh dan diverifikasi (SHA-256 cocok).",
    }
