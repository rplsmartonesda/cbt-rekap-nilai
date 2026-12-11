# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller cross-platform spec for CBT Rekap Nilai (Windows --onedir & macOS .app)."""

import re
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

PACKAGING_DIR = Path(SPECPATH).resolve()
REPO_ROOT = PACKAGING_DIR.parent
BACKEND_DIR = REPO_ROOT / "backend"
STATIC_DIR = BACKEND_DIR / "static"
ICON_ICO = PACKAGING_DIR / "app_icon.ico"
ICON_ICNS = PACKAGING_DIR / "app_icon.icns"

if not (STATIC_DIR / "index.html").is_file():
    raise SystemExit(
        f"ERROR: Frontend belum di-build ke {STATIC_DIR}. Jalankan 'npm run build' di frontend/ terlebih dahulu."
    )


def _read_app_version() -> str:
    """Resolve version from injected _build_meta.py or config.py fallback."""
    for candidate in (BACKEND_DIR / "app" / "_build_meta.py", BACKEND_DIR / "app" / "config.py"):
        if candidate.is_file():
            text = candidate.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r'APP_VERSION\s*=\s*["\']([^"\']+)["\']', text)
            if m:
                return m.group(1).strip().lstrip("vV")
    return "0.1.0"


APP_VERSION = _read_app_version()

datas = [
    (str(STATIC_DIR), "static"),
    (str(BACKEND_DIR / "app" / "assets" / "school_master_style.xlsx"), "app/assets"),
    (str(BACKEND_DIR / "app" / "assets" / "tu_report_style.xlsx"), "app/assets"),
]
binaries = []

# Collect PyWebView runtime assets (Windows adds pythonnet & clr_loader; macOS uses Cocoa/WebKit)
_collect_pkgs = ["webview"]
if IS_WIN:
    _collect_pkgs += ["pythonnet", "clr_loader"]

for pkg in _collect_pkgs:
    datas += collect_data_files(pkg)
    binaries += collect_dynamic_libs(pkg)

hiddenimports = [
    # Uvicorn runtime
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    # FastAPI / Starlette / Pydantic / Multipart
    "fastapi",
    "pydantic",
    "pydantic_core",
    "multipart",
    "python_multipart",
    "anyio",
    "anyio._backends._asyncio",
    # Excel & SQLite
    "xlrd",
    "openpyxl",
    "sqlite3",
    # PyWebView core
    "webview",
]

if IS_WIN:
    hiddenimports += [
        "webview.platforms.winforms",
        "webview.platforms.edgechromium",
        "clr",
        "pythonnet",
    ]
elif IS_MAC:
    hiddenimports += [
        "webview.platforms.cocoa",
        "objc",
        "Foundation",
        "AppKit",
        "WebKit",
    ]

hiddenimports += collect_submodules("app")

excludes = [
    "pandas",
    "numpy",
    "scipy",
    "matplotlib",
    "tkinter",
    "_tkinter",
    "pytest",
    "IPython",
    "PIL",
    "Pillow",
    "jupyter",
    "notebook",
]

block_cipher = None

a = Analysis(
    [str(BACKEND_DIR / "run_desktop.py")],
    pathex=[str(BACKEND_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

_exe_icon = None
if IS_WIN and ICON_ICO.is_file():
    _exe_icon = str(ICON_ICO)
elif IS_MAC and ICON_ICNS.is_file():
    _exe_icon = str(ICON_ICNS)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CBTRekapNilai",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=_exe_icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CBTRekapNilai",
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name="CBT Rekap Nilai.app",
        icon=str(ICON_ICNS) if ICON_ICNS.is_file() else None,
        bundle_identifier="id.sch.smkantartika1sda.cbtrekapnilai",
        info_plist={
            "CFBundleName": "CBT Rekap Nilai",
            "CFBundleDisplayName": "CBT Rekap Nilai",
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
            "NSAppTransportSecurity": {
                "NSAllowsLocalNetworking": True,
            },
        },
    )
