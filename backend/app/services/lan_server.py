"""Dual-Listener LAN ASGI Gateway (PIN gate + host-only endpoint guard) & Uvicorn lifecycle manager."""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.request
from http.cookies import SimpleCookie
from typing import Any, Callable

import uvicorn

from app.services.lan_service import (
    LAN_COOKIE_NAME,
    LanConfig,
    verify_lan_session_token,
)

# Public API paths allowed for unauthenticated LAN clients so the PIN gate UI can boot & login
_LAN_PUBLIC_API_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/system/health"),
    ("GET", "/api/system/lan/client-status"),
    ("POST", "/api/system/lan/verify-pin"),
    ("POST", "/api/system/lan/logout"),
}

# Host-only sensitive endpoints strictly blocked (HTTP 403) when accessed via LAN listener
_LAN_FORBIDDEN_PREFIXES: tuple[str, ...] = (
    "/api/system/lan/config",
    "/api/system/lan/restart",
    "/api/system/updates/install",
)


def _extract_cookie(headers: list[tuple[bytes, bytes]], name: str) -> str | None:
    """Parse a specific cookie value from raw ASGI HTTP request headers."""
    for key, val in headers:
        if key.lower() == b"cookie":
            cookie = SimpleCookie()
            try:
                cookie.load(val.decode("latin-1"))
            except Exception:
                continue
            morsel = cookie.get(name)
            if morsel is not None:
                return morsel.value
    return None


async def _send_json_response(send: Any, status_code: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"cache-control", b"no-store"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class LanGatewayApp:
    """ASGI 3.0 wrapper applied ONLY to the secondary LAN (`0.0.0.0:<port>`) listener.

    Responsibilities:
    1. Marks `scope["state"]["is_lan_client"] = True` for downstream route handlers.
    2. Blocks sensitive host-only endpoints with HTTP 403 (`LAN_FORBIDDEN`).
    3. Enforces HMAC-signed HttpOnly PIN session cookie on `/api/*` when `pin_required` is True,
       while allowing static SPA assets and public PIN auth endpoints through.
    """

    def __init__(self, inner_app: Any, config_getter: Callable[[], LanConfig]) -> None:
        self.inner_app = inner_app
        self.config_getter = config_getter

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.inner_app(scope, receive, send)
            return

        state = scope.setdefault("state", {})
        state["is_lan_client"] = True

        path: str = scope.get("path", "") or "/"
        method: str = str(scope.get("method", "GET")).upper()

        # 1. Block host-only sensitive endpoints from LAN clients
        for forbidden_prefix in _LAN_FORBIDDEN_PREFIXES:
            if path == forbidden_prefix or path.startswith(forbidden_prefix + "/"):
                await _send_json_response(
                    send,
                    403,
                    {
                        "detail": "Aksi ini hanya dapat dilakukan langsung dari komputer server (host desktop).",
                        "code": "LAN_FORBIDDEN",
                    },
                )
                return

        # 2. Evaluate PIN authentication status
        cfg = self.config_getter()
        cookie_token = _extract_cookie(scope.get("headers") or [], LAN_COOKIE_NAME)
        is_authenticated = (
            True if not cfg.pin_required else verify_lan_session_token(cookie_token, cfg)
        )
        state["lan_authenticated"] = is_authenticated

        # 3. Allow CORS preflight, static assets, SPA routes, and explicit public auth endpoints
        if method == "OPTIONS" or not path.startswith("/api/"):
            await self.inner_app(scope, receive, send)
            return

        if (method, path) in _LAN_PUBLIC_API_ROUTES:
            await self.inner_app(scope, receive, send)
            return

        # 4. Require valid PIN session cookie for all other /api/* endpoints
        if cfg.pin_required and not is_authenticated:
            await _send_json_response(
                send,
                401,
                {
                    "detail": "PIN akses LAN diperlukan.",
                    "code": "LAN_PIN_REQUIRED",
                },
            )
            return

        await self.inner_app(scope, receive, send)


def _probe_port_available(host: str, port: int) -> tuple[bool, str | None]:
    """Check whether `(host, port)` can be bound cleanly before launching Uvicorn."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # On Windows, SO_EXCLUSIVEADDRUSE prevents false positives; fallback to plain bind
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except OSError:
                pass
        sock.bind((host, port))
        return True, None
    except OSError as exc:
        return False, (
            f"Port {port} sedang digunakan aplikasi lain atau tidak diizinkan sistem ({exc}). "
            "Coba pilih nomor port lain (mis. 8089)."
        )
    finally:
        sock.close()


def _wait_for_lan_health(port: int, thread: threading.Thread, timeout_seconds: float = 4.0) -> bool:
    """Wait until the LAN Uvicorn listener responds HTTP 200 on `/api/system/health`."""
    url = f"http://127.0.0.1:{port}/api/system/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if not thread.is_alive():
            return False
        try:
            with opener.open(url, timeout=0.4) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.06)
    return False


class LanServerManager:
    """Dynamically start, restart, and stop the secondary `0.0.0.0:<port>` Uvicorn listener."""

    def __init__(
        self,
        inner_app: Any,
        config_getter: Callable[[], LanConfig],
        *,
        bind_host: str = "0.0.0.0",
    ) -> None:
        self._inner_app = inner_app
        self._config_getter = config_getter
        self._bind_host = bind_host
        self._lock = threading.Lock()
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._active_port: int | None = None
        self._last_error: str | None = None

    def _is_running_unlocked(self) -> bool:
        return (
            self._server is not None
            and self._thread is not None
            and self._thread.is_alive()
            and self._active_port is not None
        )

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            running = self._is_running_unlocked()
            return {
                "running": running,
                "active_port": self._active_port if running else None,
                "last_error": self._last_error,
            }

    def start(self, port: int) -> tuple[bool, str | None]:
        """Start the LAN listener on `0.0.0.0:<port>` cleanly in a daemon thread."""
        with self._lock:
            if self._is_running_unlocked() and self._active_port == port:
                self._last_error = None
                return True, None

            self._stop_unlocked()

            ok, probe_err = _probe_port_available(self._bind_host, port)
            if not ok:
                self._last_error = probe_err
                return False, probe_err

            gateway = LanGatewayApp(self._inner_app, self._config_getter)
            config = uvicorn.Config(
                gateway,
                host=self._bind_host,
                port=port,
                log_level="warning",
                log_config=None,
                access_log=False,
            )
            server = uvicorn.Server(config)
            server.install_signal_handlers = lambda: None  # type: ignore[method-assign]

            run_error: list[str] = []

            def _run_server() -> None:
                try:
                    server.run()
                except BaseException as exc:
                    run_error.append(str(exc))

            thread = threading.Thread(
                target=_run_server,
                name=f"uvicorn-lan-{port}",
                daemon=True,
            )
            thread.start()

            if not _wait_for_lan_health(port, thread, timeout_seconds=5.0):
                server.should_exit = True
                if thread.is_alive():
                    thread.join(timeout=2.0)
                detail = run_error[0] if run_error else f"Listener LAN pada port {port} gagal merespons."
                self._last_error = f"Gagal menyalakan server LAN di port {port}: {detail}"
                self._server = None
                self._thread = None
                self._active_port = None
                return False, self._last_error

            self._server = server
            self._thread = thread
            self._active_port = port
            self._last_error = None
            return True, None

    def _stop_unlocked(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._server = None
        self._thread = None
        self._active_port = None

    def stop(self) -> None:
        with self._lock:
            self._stop_unlocked()
            self._last_error = None

    def apply_config(self, cfg: LanConfig) -> dict[str, Any]:
        """Synchronize listener state (start/restart/stop) with `cfg`."""
        if not cfg.enabled:
            self.stop()
            return self.get_status()

        # Start or restart only if stopped or port changed (PIN changes apply live without restart!)
        status = self.get_status()
        if status["running"] and status["active_port"] == cfg.port:
            return status

        self.start(cfg.port)
        return self.get_status()
