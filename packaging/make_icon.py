"""Generate multi-size Windows `app_icon.ico` from `frontend/public/LOGO-ANTARTIKA.png`."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image

ICON_SIZES = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def make_icon(source_png: Path, output_ico: Path) -> Path:
    if not source_png.is_file():
        raise FileNotFoundError(f"Logo sumber tidak ditemukan: {source_png}")

    img = Image.open(source_png).convert("RGBA")

    # Pad into a centered transparent square so non-square logos never stretch
    side = max(img.width, img.height)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(img, ((side - img.width) // 2, (side - img.height) // 2), img)

    output_ico.parent.mkdir(parents=True, exist_ok=True)
    square.save(output_ico, format="ICO", sizes=ICON_SIZES)
    return output_ico


def main() -> int:
    packaging_dir = Path(__file__).resolve().parent
    repo_root = packaging_dir.parent
    parser = argparse.ArgumentParser(description="Konversi PNG logo sekolah menjadi app_icon.ico multi-size.")
    parser.add_argument(
        "--source",
        type=Path,
        default=repo_root / "frontend" / "public" / "LOGO-ANTARTIKA.png",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=packaging_dir / "app_icon.ico",
    )
    args = parser.parse_args()
    out = make_icon(args.source, args.output)
    print(f"Ikon berhasil dibuat: {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
