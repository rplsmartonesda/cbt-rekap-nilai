"""FastAPI application factory for CBT Rekap Nilai."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import attendance, conversions, exports, imports, lan, recap, sessions, snapshots, system, updates
from app.config import APP_NAME, APP_VERSION, get_db_path, get_static_dir
from app.db.migrations import init_db


def create_app(
    *,
    db_path: Path | str | None = None,
    static_dir: Path | str | None = None,
    staging_dir: Path | str | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_db = Path(db_path) if db_path is not None else get_db_path()
    init_db(resolved_db)

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.state.db_path = resolved_db
    app.state.lan_data_dir = resolved_db.parent
    app.state.lan_manager = None
    app.state.staging_dir = Path(staging_dir) if staging_dir is not None else None
    app.state.allow_installer_launch = False
    app.state.desktop_shutdown_cb = None

    # Allow local Vite dev server & loopback WebView origins
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5500",
            "http://127.0.0.1:5500",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition", "X-Export-Sheets"],
    )

    # Structured Indonesian error handlers
    @app.exception_handler(ValueError)
    async def value_error_handler(_request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(FileNotFoundError)
    async def file_not_found_handler(_request: Request, exc: FileNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_error_handler(
        _request: Request, exc: sqlite3.IntegrityError
    ) -> JSONResponse:
        msg = str(exc)
        if "UNIQUE constraint failed: exam_sessions.name" in msg:
            detail = "Nama sesi ujian sudah digunakan. Gunakan nama lain."
        elif "UNIQUE constraint failed: subjects" in msg:
            detail = "Nama mata pelajaran sudah ada pada tingkat tersebut."
        else:
            detail = f"Data melanggar aturan integritas database: {msg}"
        return JSONResponse(status_code=409, content={"detail": detail})

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []))
        msg = first.get("msg", "Input tidak valid.")
        return JSONResponse(
            status_code=422,
            content={
                "detail": f"Data permintaan tidak valid ({loc}): {msg}" if loc else msg,
                "errors": exc.errors(),
            },
        )

    # Mount API routers
    app.include_router(system.router)
    app.include_router(lan.router)
    app.include_router(updates.router)
    app.include_router(sessions.router)
    app.include_router(imports.router)
    app.include_router(recap.router)
    app.include_router(attendance.router)
    app.include_router(conversions.router)
    app.include_router(exports.router)
    app.include_router(snapshots.router)

    # Serve compiled offline frontend assets when available
    resolved_static = Path(static_dir) if static_dir is not None else get_static_dir()
    if resolved_static.is_dir():
        assets_dir = resolved_static / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse(
                    status_code=404,
                    content={"detail": f"Endpoint '/{full_path}' tidak ditemukan."},
                )
            candidate = (resolved_static / full_path).resolve()
            try:
                candidate.relative_to(resolved_static.resolve())
            except ValueError:
                return JSONResponse(status_code=404, content={"detail": "File tidak ditemukan."})

            if full_path and candidate.is_file():
                return FileResponse(candidate)

            index_file = resolved_static / "index.html"
            if index_file.is_file():
                return FileResponse(index_file)
            return JSONResponse(status_code=404, content={"detail": "Frontend belum di-build."})

    return app

