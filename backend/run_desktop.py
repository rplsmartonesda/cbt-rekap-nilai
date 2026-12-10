"""PyWebView desktop entry point for CBT Rekap Nilai (Windows & macOS offline app)."""

from __future__ import annotations

import argparse
import ctypes
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

# Ensure backend/ is importable when launched directly via `python run_desktop.py`
_BACKEND_DIR = Path(__file__).resolve().parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

import uvicorn  # noqa: E402

from app.config import (  # noqa: E402
    APP_NAME,
    APP_VERSION,
    get_data_dir,
    get_db_path,
    get_static_dir,
    is_frozen,
)
from app.main import create_app  # noqa: E402
from app.services.lan_server import LanServerManager  # noqa: E402
from app.services.lan_service import load_lan_config  # noqa: E402

MUTEX_NAME = "Global\\CBTRekapNilaiSingleInstanceMutex"
ERROR_ALREADY_EXISTS = 183
WINDOW_TITLE = "CBT Rekap Nilai — SMK Antartika 1 Sidoarjo"


def _ensure_stdio_streams() -> None:
    """Prevent crashes in windowed PyInstaller builds (`console=False`) where stdout/stderr is None."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115


def show_native_alert(title: str, message: str, *, error: bool = False) -> None:
    """Display a native OS alert dialog (Windows MessageBoxW, macOS osascript, fallback stderr)."""
    if sys.platform == "win32":
        flags = 0x10 if error else 0x40  # MB_ICONERROR | MB_ICONINFORMATION
        ctypes.windll.user32.MessageBoxW(None, message, title, flags)
        return

    if sys.platform == "darwin":
        alert_kind = "critical" if error else "informational"
        script_lines = [
            "on run argv",
            f"display alert (item 1 of argv) message (item 2 of argv) as {alert_kind}",
            "end run",
        ]
        cmd = ["osascript"]
        for line in script_lines:
            cmd.extend(["-e", line])
        cmd.extend(["--", title, message])
        try:
            subprocess.run(cmd, check=False, timeout=15)
            return
        except Exception:
            pass

    print(f"[{title}] {message}", file=sys.stderr if error else sys.stdout)


# Backwards-compatible internal alias
_show_message_box = show_native_alert


def _acquire_single_instance_lock() -> Any:
    """Acquire an OS-level single-instance lock.

    Returns:
      - Windows: integer mutex handle (or 0 if unavailable), or None if already running.
      - macOS/POSIX: open locked file handle, or None if already running.
    """
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if not handle:
            return 0
        last_error = kernel32.GetLastError()
        if last_error == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return None
        return int(handle)

    try:
        import fcntl  # POSIX-only (macOS/Linux)
    except ImportError:
        return 0

    lock_path = get_data_dir() / ".instance.lock"
    fh = lock_path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    try:
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()))
        fh.flush()
    except OSError:
        pass
    return fh


def _release_single_instance_lock(handle: Any) -> None:
    if not handle:
        return
    if sys.platform == "win32":
        if isinstance(handle, int):
            ctypes.windll.kernel32.CloseHandle(handle)
        return
    try:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    try:
        handle.close()
    except Exception:
        pass


def _find_free_port() -> int:
    """Bind to port 0 on loopback to obtain a guaranteed free ephemeral port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(sock.getsockname()[1])


def _http_get_status(url: str, timeout: float = 1.0) -> int:
    """Perform a loopback HTTP GET bypassing any OS proxy."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=timeout) as resp:
        return int(resp.status)


def _wait_for_server_health(port: int, timeout_seconds: float = 10.0) -> bool:
    """Poll `/api/system/health` until Uvicorn responds HTTP 200 (bypassing any OS proxy)."""
    url = f"http://127.0.0.1:{port}/api/system/health"
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            if _http_get_status(url, timeout=0.5) == 200:
                return True
        except Exception:
            time.sleep(0.08)
    return False


def _run_verify_frozen() -> int:
    """Headless self-verification mode for CI runners (Windows & macOS).

    Verifies static frontend assets, SQLite initialization, FastAPI `/api/system/health`,
    and `/` SPA response without opening any GUI window.
    """
    static_dir = get_static_dir()
    index_file = static_dir / "index.html"
    if not index_file.is_file():
        print(f"[verify-frozen] ERROR: static index.html tidak ditemukan di {index_file}", file=sys.stderr)
        return 1

    server: uvicorn.Server | None = None
    server_thread: threading.Thread | None = None
    try:
        port = _find_free_port()
        app = create_app(static_dir=static_dir)

        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
            log_config=None,
            access_log=False,
        )
        server = uvicorn.Server(config)
        server.install_signal_handlers = lambda: None  # type: ignore[method-assign]

        server_thread = threading.Thread(target=server.run, name="uvicorn-verify", daemon=True)
        server_thread.start()

        if not _wait_for_server_health(port, timeout_seconds=10.0):
            print("[verify-frozen] ERROR: /api/system/health gagal merespons 200.", file=sys.stderr)
            return 1

        root_status = _http_get_status(f"http://127.0.0.1:{port}/", timeout=2.0)
        if root_status != 200:
            print(f"[verify-frozen] ERROR: GET / mengembalikan HTTP {root_status}.", file=sys.stderr)
            return 1

        db_path = get_db_path()
        if not db_path.is_file():
            print(f"[verify-frozen] ERROR: database SQLite tidak ditemukan di {db_path}.", file=sys.stderr)
            return 1

        print(
            f"[verify-frozen] OK: version={APP_VERSION}, platform={sys.platform}, "
            f"static={static_dir}, db={db_path}"
        )
        return 0
    finally:
        if server is not None:
            server.should_exit = True
        if server_thread is not None and server_thread.is_alive():
            server_thread.join(timeout=3.0)


def _reveal_file_windows(target: Path) -> bool:
    """Open Windows Explorer to the exact parent folder and highlight `target`.

    Avoids the notorious `explorer.exe "/select,C:\\path with spaces"` quoting bug
    where Python's `subprocess.list2cmdline` wraps `/select,` inside quotes and causes
    Windows Explorer to silently fall back to the default Documents folder.
    """
    win_path = os.path.normpath(str(target.resolve()))

    # 1. Preferred: Official Win32 Shell API (handles spaces, commas, OneDrive, Unicode)
    try:
        ole32 = ctypes.windll.ole32
        shell32 = ctypes.windll.shell32
        shell32.ILCreateFromPathW.argtypes = [ctypes.c_wchar_p]
        shell32.ILCreateFromPathW.restype = ctypes.c_void_p
        shell32.SHOpenFolderAndSelectItems.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_ulong,
        ]
        shell32.SHOpenFolderAndSelectItems.restype = ctypes.c_long
        shell32.ILFree.argtypes = [ctypes.c_void_p]
        shell32.ILFree.restype = None

        hr_init = ole32.CoInitialize(None)
        try:
            pidl = shell32.ILCreateFromPathW(win_path)
            if pidl:
                try:
                    hr = shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
                    if hr == 0:
                        return True
                finally:
                    shell32.ILFree(pidl)
        finally:
            if hr_init in (0, 1):
                ole32.CoUninitialize()
    except Exception:
        pass

    # 2. Fallback: Canonical explorer.exe CLI with `/select,` UNQUOTED and only the path quoted
    subprocess.Popen(f'explorer.exe /select,"{win_path}"')
    return True


class DesktopJsApi:
    """JavaScript bridge exposed to the frontend at `window.pywebview.api`."""

    def __init__(self, on_confirm_close: Any = None) -> None:
        self._window: Any = None
        self._on_confirm_close = on_confirm_close

    def bind_window(self, window: Any) -> None:
        self._window = window

    def confirm_close_app(self) -> bool:
        """Close the desktop window cleanly after the user confirms in the React modal."""
        if self._on_confirm_close is not None:
            timer = threading.Timer(0.05, self._on_confirm_close)
            timer.daemon = True
            timer.start()
            return True
        return False

    def save_xlsx_dialog(self, default_filename: str = "DAFTAR_NILAI_CBT.xlsx") -> str | None:
        """Open native OS Save File Dialog for `.xlsx` export."""
        if self._window is None:
            return None
        import webview

        dialog_type = (
            webview.FileDialog.SAVE if hasattr(webview, "FileDialog") else webview.SAVE_DIALOG
        )
        selected = self._window.create_file_dialog(
            dialog_type,
            save_filename=default_filename,
            file_types=("Excel Workbook (*.xlsx)",),
        )
        if not selected:
            return None
        path_str = selected[0] if isinstance(selected, (list, tuple)) else str(selected)
        if not path_str:
            return None
        if not path_str.lower().endswith(".xlsx"):
            path_str += ".xlsx"
        return path_str

    def reveal_file(self, file_path: str) -> bool:
        """Open Windows Explorer or macOS Finder and highlight the exported file."""
        if not file_path:
            return False
        target = Path(file_path).resolve()
        if not target.exists():
            return False
        if sys.platform == "win32":
            return _reveal_file_windows(target)
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(target)])
            return True
        return False

    def get_desktop_info(self) -> dict[str, Any]:
        """Return runtime desktop metadata for the frontend."""
        return {
            "desktop": True,
            "frozen": is_frozen(),
            "platform": sys.platform,
            "app_name": APP_NAME,
            "app_version": APP_VERSION,
            "data_dir": str(get_data_dir()),
            "static_dir": str(get_static_dir()),
        }


def main(argv: list[str] | None = None) -> int:
    _ensure_stdio_streams()
    parser = argparse.ArgumentParser(description=f"{APP_NAME} Desktop")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Aktifkan DevTools PyWebView untuk debugging.",
    )
    parser.add_argument(
        "--smoke-close-after",
        type=float,
        default=None,
        help="Otomatis tutup jendela setelah N detik (untuk smoke test otomatis).",
    )
    parser.add_argument(
        "--verify-frozen",
        action="store_true",
        help="Verifikasi headless (DB SQLite, aset static, FastAPI /health & /) tanpa membuka GUI.",
    )
    args = parser.parse_args(argv)

    if args.verify_frozen:
        return _run_verify_frozen()

    smoke_delay = args.smoke_close_after
    if smoke_delay is None:
        env_smoke = os.environ.get("CBT_REKAP_SMOKE_CLOSE_SECONDS", "").strip()
        if env_smoke:
            smoke_delay = float(env_smoke)

    # Skip global single-instance lock during automated isolated smoke tests
    # so running a build while a dev instance is open never blocks on an alert dialog.
    lock_handle = 0 if smoke_delay is not None else _acquire_single_instance_lock()
    if lock_handle is None:
        show_native_alert(
            APP_NAME,
            f"{APP_NAME} sudah sedang berjalan.\nPeriksa jendela aplikasi yang sudah terbuka.",
            error=False,
        )
        return 0

    server: uvicorn.Server | None = None
    server_thread: threading.Thread | None = None
    lan_manager: LanServerManager | None = None
    window_ref: dict[str, Any] = {"window": None}

    try:
        static_dir = get_static_dir()
        if not (static_dir / "index.html").is_file():
            show_native_alert(
                APP_NAME,
                f"Aset tampilan frontend tidak ditemukan di:\n{static_dir}\n\n"
                "Pastikan frontend sudah di-build ('npm run build').",
                error=True,
            )
            return 1

        port = _find_free_port()
        app = create_app(static_dir=static_dir)

        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
            log_config=None,
            access_log=False,
        )
        server = uvicorn.Server(config)
        # Prevent Uvicorn from installing signal handlers inside non-main thread
        server.install_signal_handlers = lambda: None  # type: ignore[method-assign]

        allow_close = {"ok": False}

        def _shutdown_desktop() -> None:
            allow_close["ok"] = True
            if lan_manager is not None:
                lan_manager.stop()
            if server is not None:
                server.should_exit = True
            win = window_ref.get("window")
            if win is not None:
                try:
                    win.destroy()
                except Exception:
                    pass

        app.state.allow_installer_launch = True
        app.state.desktop_shutdown_cb = _shutdown_desktop

        lan_data_dir = app.state.lan_data_dir
        lan_manager = LanServerManager(
            app,
            lambda: load_lan_config(data_dir=lan_data_dir),
        )
        app.state.lan_manager = lan_manager

        server_thread = threading.Thread(target=server.run, name="uvicorn-local", daemon=True)
        server_thread.start()

        if not _wait_for_server_health(port, timeout_seconds=10.0):
            show_native_alert(
                APP_NAME,
                "Server lokal gagal memulai dalam 10 detik. Silakan coba jalankan ulang aplikasi.",
                error=True,
            )
            return 1

        # Auto-start secondary LAN listener if enabled in lan_config.json (never crashes desktop if port busy)
        if smoke_delay is None:
            try:
                lan_cfg = load_lan_config(data_dir=lan_data_dir)
                if lan_cfg.enabled:
                    lan_manager.apply_config(lan_cfg)
            except Exception:
                pass

        import webview

        js_api = DesktopJsApi(on_confirm_close=_shutdown_desktop)
        window = webview.create_window(
            title=WINDOW_TITLE,
            url=f"http://127.0.0.1:{port}",
            width=1360,
            height=840,
            min_size=(1024, 680),
            js_api=js_api,
            background_color="#F6F7F9",
        )
        js_api.bind_window(window)
        window_ref["window"] = window

        def _on_closing() -> bool:
            if allow_close["ok"] or smoke_delay is not None:
                return True
            # Trigger custom React close confirmation modal asynchronously (avoid UI thread deadlock)
            def _ask_frontend() -> None:
                try:
                    window.evaluate_js(
                        "window.__CBT_REQUEST_CLOSE__ && window.__CBT_REQUEST_CLOSE__()"
                    )
                except Exception:
                    _shutdown_desktop()

            threading.Thread(target=_ask_frontend, daemon=True).start()
            return False

        def _on_closed() -> None:
            if lan_manager is not None:
                lan_manager.stop()
            if server is not None:
                server.should_exit = True

        window.events.closing += _on_closing
        window.events.closed += _on_closed

        def _on_loaded() -> None:
            if smoke_delay is not None and smoke_delay >= 0:
                timer = threading.Timer(smoke_delay, _shutdown_desktop)
                timer.daemon = True
                timer.start()

        window.events.loaded += _on_loaded

        try:
            if sys.platform == "win32":
                webview.start(gui="edgechromium", debug=bool(args.debug))
            else:
                webview.start(debug=bool(args.debug))
        except Exception as exc:
            if sys.platform == "win32":
                show_native_alert(
                    f"{APP_NAME} — WebView2 Runtime Diperlukan",
                    "Gagal membuka jendela aplikasi desktop.\n\n"
                    "Pastikan Microsoft Edge WebView2 Runtime sudah terpasang di Windows Anda.\n"
                    "Unduh Evergreen Standalone Installer dari Microsoft lalu jalankan ulang aplikasi.\n\n"
                    f"Detail teknis: {exc}",
                    error=True,
                )
            else:
                show_native_alert(
                    f"{APP_NAME} — Gagal Membuka Jendela",
                    "Gagal membuka jendela aplikasi desktop.\n\n"
                    f"Detail teknis: {exc}",
                    error=True,
                )
            return 1

        return 0
    finally:
        if lan_manager is not None:
            lan_manager.stop()
        if server is not None:
            server.should_exit = True
        if server_thread is not None and server_thread.is_alive():
            server_thread.join(timeout=3.0)
        _release_single_instance_lock(lock_handle)


if __name__ == "__main__":
    raise SystemExit(main())
