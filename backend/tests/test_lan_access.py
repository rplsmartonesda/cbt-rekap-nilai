"""Unit & integration tests for Mode Akses LAN (config, IP discovery, PIN gate, 403 guards, dual-listener)."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.lan_server import LanGatewayApp, LanServerManager
from app.services.lan_service import (
    DEFAULT_LAN_PORT,
    LAN_COOKIE_NAME,
    PinRateLimiter,
    _ip_sort_key,
    _is_usable_lan_ip,
    get_lan_config_path,
    get_lan_ipv4_addresses,
    load_lan_config,
    make_lan_session_token,
    update_lan_config,
    validate_pin,
    validate_port,
    verify_lan_session_token,
)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_lan_config_persistence_validation_and_ip_discovery(tmp_path: Path) -> None:
    cfg_path = get_lan_config_path(tmp_path)
    assert not cfg_path.exists()

    # Auto-create default lan_config.json
    cfg = load_lan_config(data_dir=tmp_path)
    assert cfg_path.is_file()
    assert cfg.enabled is False
    assert cfg.port == DEFAULT_LAN_PORT
    assert cfg.pin_required is True
    assert len(cfg.pin) == 6 and cfg.pin.isdigit()
    assert len(cfg.secret) == 64

    # Port & PIN validation
    assert validate_port(8088) == 8088
    assert validate_pin("123456") == "123456"
    for bad_port in (80, 1023, 65536, True, "abc"):
        with pytest.raises(ValueError):
            validate_port(bad_port)
    for bad_pin in ("123", "123456789", "12ab56", "", 123456):
        with pytest.raises(ValueError):
            validate_pin(bad_pin)

    # Persist updates
    updated = update_lan_config(
        data_dir=tmp_path,
        enabled=True,
        port=8099,
        pin="654321",
        pin_required=True,
    )
    reloaded = load_lan_config(data_dir=tmp_path)
    assert reloaded == updated
    assert reloaded.enabled is True
    assert reloaded.port == 8099
    assert reloaded.pin == "654321"

    # Cookie signing & instant invalidation on PIN change
    tok = make_lan_session_token(reloaded)
    assert verify_lan_session_token(tok, reloaded) is True
    changed = update_lan_config(data_dir=tmp_path, pin="998877")
    assert verify_lan_session_token(tok, changed) is False

    # IP filtering & RFC1918 private ordering
    assert _is_usable_lan_ip("127.0.0.1") is False
    assert _is_usable_lan_ip("169.254.12.34") is False
    assert _is_usable_lan_ip("0.0.0.0") is False
    assert _is_usable_lan_ip("192.168.1.50") is True
    assert _is_usable_lan_ip("10.0.0.5") is True
    assert _is_usable_lan_ip("172.16.5.9") is True

    sample_ips = ["8.8.8.8", "172.20.1.5", "10.0.0.2", "192.168.1.50"]
    ordered = sorted(sample_ips, key=lambda ip: _ip_sort_key(ip, primary_ip="10.0.0.2"))
    assert ordered[0] == "10.0.0.2"
    assert ordered[1] == "192.168.1.50"
    assert ordered[-1] == "8.8.8.8"

    # Real runtime IP discovery never returns loopback or link-local
    detected = get_lan_ipv4_addresses()
    assert all(not ip.startswith("127.") and not ip.startswith("169.254.") for ip in detected)


def test_lan_gateway_pin_flow_invalidation_and_host_only_guards(tmp_path: Path) -> None:
    static_dir = tmp_path / "static"
    static_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text("<!doctype html><html><body>OK</body></html>", encoding="utf-8")

    db_file = tmp_path / "lan_test.db"
    inner_app = create_app(db_path=db_file, static_dir=static_dir, staging_dir=tmp_path / "staging")

    # Seed predictable PIN
    cfg = update_lan_config(data_dir=tmp_path, enabled=True, port=8088, pin="112233", pin_required=True)

    # 1. Desktop Host client (unwrapped inner_app) has full access without PIN
    host_client = TestClient(inner_app)
    r_host_status = host_client.get("/api/system/lan/client-status")
    assert r_host_status.status_code == 200
    assert r_host_status.json() == {
        "is_lan_client": False,
        "pin_required": True,
        "authenticated": True,
    }
    r_host_cfg = host_client.get("/api/system/lan/config")
    assert r_host_cfg.status_code == 200
    assert r_host_cfg.json()["pin"] == "112233"

    # 2. LAN client (wrapped in LanGatewayApp)
    gateway = LanGatewayApp(inner_app, lambda: load_lan_config(data_dir=tmp_path))
    lan_client = TestClient(gateway)

    # Public routes allowed without cookie: SPA /, /api/system/health, /api/system/lan/client-status
    assert lan_client.get("/").status_code == 200
    assert lan_client.get("/api/system/health").status_code == 200
    r_lan_status = lan_client.get("/api/system/lan/client-status")
    assert r_lan_status.status_code == 200
    assert r_lan_status.json() == {
        "is_lan_client": True,
        "pin_required": True,
        "authenticated": False,
    }

    # Protected API blocked with 401 LAN_PIN_REQUIRED before PIN login
    r_unauth = lan_client.get("/api/sessions")
    assert r_unauth.status_code == 401
    assert r_unauth.json()["code"] == "LAN_PIN_REQUIRED"

    # Wrong PIN -> 401
    r_bad_pin = lan_client.post("/api/system/lan/verify-pin", json={"pin": "000000"})
    assert r_bad_pin.status_code == 401

    # Correct PIN -> 200 + HttpOnly session cookie
    r_ok_pin = lan_client.post("/api/system/lan/verify-pin", json={"pin": cfg.pin})
    assert r_ok_pin.status_code == 200
    assert r_ok_pin.json()["authenticated"] is True
    assert LAN_COOKIE_NAME in r_ok_pin.cookies

    # Now authenticated -> /api/sessions returns 200
    assert lan_client.get("/api/system/lan/client-status").json()["authenticated"] is True
    assert lan_client.get("/api/sessions").status_code == 200

    # Sensitive host-only endpoints MUST return 403 even when LAN client is authenticated!
    assert lan_client.get("/api/system/lan/config").status_code == 403
    assert lan_client.put("/api/system/lan/config", json={"enabled": False}).status_code == 403
    r_upd_block = lan_client.post(
        "/api/system/updates/install",
        json={
            "download_url": "https://example.com/Setup.exe",
            "sha256": "a" * 64,
            "installer_name": "Setup.exe",
        },
    )
    assert r_upd_block.status_code == 403

    # Proctor changes PIN on host -> old tablet cookie is IMMEDIATELY invalidated (401)!
    r_regen = host_client.put("/api/system/lan/config", json={"regenerate_pin": True})
    assert r_regen.status_code == 200
    new_pin = r_regen.json()["pin"]
    if new_pin == cfg.pin:
        r_regen = host_client.put("/api/system/lan/config", json={"pin": "778899"})
        new_pin = "778899"

    r_stale = lan_client.get("/api/sessions")
    assert r_stale.status_code == 401
    assert r_stale.json()["code"] == "LAN_PIN_REQUIRED"

    # Re-authenticate with new PIN -> 200 again, then logout -> 401
    assert lan_client.post("/api/system/lan/verify-pin", json={"pin": new_pin}).status_code == 200
    assert lan_client.get("/api/sessions").status_code == 200
    assert lan_client.post("/api/system/lan/logout").status_code == 200
    assert lan_client.get("/api/sessions").status_code == 401


def test_pin_rate_limiter_blocks_after_max_failures() -> None:
    limiter = PinRateLimiter(max_failures=10, window_seconds=60.0)
    ip = "192.168.1.77"
    for _ in range(10):
        allowed, _ = limiter.check_allowed(ip)
        assert allowed is True
        limiter.record_failure(ip)

    allowed, retry_after = limiter.check_allowed(ip)
    assert allowed is False
    assert retry_after >= 1

    limiter.reset(ip)
    assert limiter.check_allowed(ip)[0] is True


def test_lan_server_manager_live_start_health_and_clean_stop(tmp_path: Path) -> None:
    db_file = tmp_path / "lan_mgr.db"
    inner_app = create_app(db_path=db_file, staging_dir=tmp_path / "staging")
    update_lan_config(data_dir=tmp_path, enabled=True, port=8088, pin="246810", pin_required=True)

    port = _find_free_port()
    manager = LanServerManager(
        inner_app,
        lambda: load_lan_config(data_dir=tmp_path),
        bind_host="127.0.0.1",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    try:
        ok, err = manager.start(port)
        assert ok is True, f"LanServerManager gagal start: {err}"
        status = manager.get_status()
        assert status["running"] is True
        assert status["active_port"] == port
        assert status["last_error"] is None

        # Public health check responds 200
        with opener.open(f"http://127.0.0.1:{port}/api/system/health", timeout=3.0) as resp:
            assert resp.status == 200

        # Protected endpoint returns 401 with LAN_PIN_REQUIRED over real TCP HTTP
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            opener.open(f"http://127.0.0.1:{port}/api/sessions", timeout=3.0)
        assert exc_info.value.code == 401
        payload = json.loads(exc_info.value.read().decode("utf-8"))
        assert payload["code"] == "LAN_PIN_REQUIRED"
    finally:
        manager.stop()

    after_stop = manager.get_status()
    assert after_stop["running"] is False
    assert after_stop["active_port"] is None
