"""Integration tests verifying FastAPI serves the 100% offline frontend bundle."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_static_dir
from app.main import create_app

_URL_RE = re.compile(r"https?://[^\s\"')<>]+", re.IGNORECASE)


def test_fastapi_serves_offline_frontend_and_zero_cdn(tmp_path: Path) -> None:
    static_dir = get_static_dir()
    assert (static_dir / "index.html").is_file(), (
        "backend/static/index.html belum ada; jalankan 'npm run build' di frontend/."
    )

    app = create_app(
        db_path=tmp_path / "fe_test.db",
        static_dir=static_dir,
        staging_dir=tmp_path / "staging",
    )
    client = TestClient(app)

    # 1. Root HTML
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "text/html" in r_root.headers["content-type"]
    html = r_root.text
    assert "CBT Rekap Nilai" in html
    # Zero external CDN links in index.html
    assert _URL_RE.findall(html) == []

    # 2. Extract and verify all built /assets/* references return 200
    asset_paths = re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
    assert len(asset_paths) >= 2
    for asset_url in asset_paths:
        r_asset = client.get(asset_url)
        assert r_asset.status_code == 200, f"Asset {asset_url} gagal dimuat"
        if asset_url.endswith(".css"):
            # Zero external font/CDN URLs in CSS
            css_urls = [
                u for u in _URL_RE.findall(r_asset.text) if not u.startswith("http://www.w3.org/")
            ]
            assert css_urls == [], f"Ditemukan URL eksternal di CSS: {css_urls}"

    # 3. Verify bundled school logo assets return 200
    for logo in ("/LOGO-ANTARTIKA.png", "/light-smartone.png"):
        r_logo = client.get(logo)
        assert r_logo.status_code == 200
        assert "image/png" in r_logo.headers["content-type"]

    # 4. SPA fallback for non-API route vs 404 JSON for unknown /api/* route
    r_spa = client.get("/rekap/kelas-x")
    assert r_spa.status_code == 200
    assert "text/html" in r_spa.headers["content-type"]

    r_api_404 = client.get("/api/endpoint-tidak-ada")
    assert r_api_404.status_code == 404
    assert "detail" in r_api_404.json()
