"""REST API endpoints for Mode Akses LAN (Wi-Fi / Intranet Sekolah)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.config import get_data_dir
from app.services.lan_service import (
    LAN_COOKIE_MAX_AGE,
    LAN_COOKIE_NAME,
    PinRateLimiter,
    get_lan_ipv4_addresses,
    load_lan_config,
    make_lan_session_token,
    update_lan_config,
    verify_lan_session_token,
    verify_pin_value,
)

router = APIRouter(prefix="/api/system/lan", tags=["lan"])

_pin_rate_limiter = PinRateLimiter(max_failures=10, window_seconds=60.0)


def _is_lan_client(request: Request) -> bool:
    return bool(getattr(request.state, "is_lan_client", False))


def _resolve_lan_data_dir(request: Request) -> Path:
    explicit = getattr(request.app.state, "lan_data_dir", None)
    if explicit is not None:
        return Path(explicit)
    return get_data_dir()


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return str(request.client.host)
    return "unknown"


def _build_config_response(request: Request) -> dict[str, Any]:
    data_dir = _resolve_lan_data_dir(request)
    cfg = load_lan_config(data_dir=data_dir)
    manager = getattr(request.app.state, "lan_manager", None)
    runtime = (
        manager.get_status()
        if manager is not None
        else {"running": False, "active_port": None, "last_error": None}
    )
    ips = get_lan_ipv4_addresses()
    effective_port = runtime["active_port"] or cfg.port
    urls = [f"http://{ip}:{effective_port}" for ip in ips]

    return {
        "enabled": cfg.enabled,
        "port": cfg.port,
        "pin": cfg.pin,
        "pin_required": cfg.pin_required,
        "running": bool(runtime["running"]),
        "active_port": runtime["active_port"],
        "last_error": runtime["last_error"],
        "ip_addresses": ips,
        "urls": urls,
        "can_manage_server": manager is not None,
    }


class VerifyPinRequest(BaseModel):
    pin: str = Field(..., min_length=1, max_length=16)


class UpdateLanConfigRequest(BaseModel):
    enabled: bool | None = None
    port: int | None = None
    pin: str | None = None
    pin_required: bool | None = None
    regenerate_pin: bool = False


@router.get("/client-status")
def get_lan_client_status(request: Request) -> dict[str, Any]:
    """Public endpoint telling the frontend whether it's on Desktop Host or LAN Browser."""
    is_lan = _is_lan_client(request)
    cfg = load_lan_config(data_dir=_resolve_lan_data_dir(request))
    if not is_lan:
        authenticated = True
    elif not cfg.pin_required:
        authenticated = True
    else:
        token = request.cookies.get(LAN_COOKIE_NAME)
        authenticated = verify_lan_session_token(token, cfg)

    return {
        "is_lan_client": is_lan,
        "pin_required": cfg.pin_required,
        "authenticated": authenticated,
    }


@router.post("/verify-pin")
def verify_lan_pin(
    body: VerifyPinRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """Authenticate a LAN client using the configured numeric PIN and issue an HttpOnly cookie."""
    ip = _client_ip(request)
    allowed, retry_after = _pin_rate_limiter.check_allowed(ip)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=(
                f"Terlalu banyak percobaan PIN salah. Silakan tunggu {retry_after} detik "
                "sebelum mencoba lagi."
            ),
        )

    cfg = load_lan_config(data_dir=_resolve_lan_data_dir(request))
    if not verify_pin_value(body.pin, cfg.pin):
        _pin_rate_limiter.record_failure(ip)
        raise HTTPException(
            status_code=401,
            detail="PIN akses LAN salah. Periksa kembali PIN 6 digit pada komputer server.",
        )

    _pin_rate_limiter.reset(ip)
    token = make_lan_session_token(cfg)
    response.set_cookie(
        key=LAN_COOKIE_NAME,
        value=token,
        max_age=LAN_COOKIE_MAX_AGE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=False,
    )
    return {
        "authenticated": True,
        "message": "PIN benar. Akses LAN berhasil dibuka.",
    }


@router.post("/logout")
def logout_lan_session(response: Response) -> dict[str, Any]:
    """Clear the LAN session cookie on this browser/tablet."""
    response.delete_cookie(key=LAN_COOKIE_NAME, path="/", samesite="lax")
    return {
        "authenticated": False,
        "message": "Sesi browser LAN telah dikunci.",
    }


@router.get("/config")
def get_lan_config_endpoint(request: Request) -> dict[str, Any]:
    """Host-only: return full LAN configuration, runtime listener state, and reachable URLs."""
    if _is_lan_client(request):
        raise HTTPException(
            status_code=403,
            detail="Pengaturan Akses LAN hanya dapat dilihat dari komputer server (host desktop).",
        )
    return _build_config_response(request)


@router.put("/config")
def update_lan_config_endpoint(
    body: UpdateLanConfigRequest,
    request: Request,
) -> dict[str, Any]:
    """Host-only: update LAN settings and dynamically start/restart/stop the LAN listener."""
    if _is_lan_client(request):
        raise HTTPException(
            status_code=403,
            detail="Pengaturan Akses LAN hanya dapat diubah dari komputer server (host desktop).",
        )

    data_dir = _resolve_lan_data_dir(request)
    cfg = update_lan_config(
        data_dir=data_dir,
        enabled=body.enabled,
        port=body.port,
        pin=body.pin,
        pin_required=body.pin_required,
        regenerate_pin=body.regenerate_pin,
    )

    manager = getattr(request.app.state, "lan_manager", None)
    if manager is not None:
        manager.apply_config(cfg)

    return _build_config_response(request)
