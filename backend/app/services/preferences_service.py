"""Persistent display & Excel export styling preferences stored in `<data_dir>/display_preferences.json`."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import get_data_dir

PREFERENCES_FILENAME = "display_preferences.json"
DEFAULT_EMPTY_CELL_COLOR = "#F1F5F9"

_HEX3_RE = re.compile(r"^#?([0-9a-fA-F]{3})$")
_HEX6_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


@dataclass(slots=True)
class DisplayPreferences:
    highlight_empty_cells: bool = False
    empty_cell_color: str = DEFAULT_EMPTY_CELL_COLOR

    def to_dict(self) -> dict[str, Any]:
        return {
            "highlight_empty_cells": bool(self.highlight_empty_cells),
            "empty_cell_color": str(self.empty_cell_color),
        }


def validate_hex_color(raw: Any) -> str:
    """Validate and normalize a CSS/Excel hex color string into uppercase `#RRGGBB`."""
    if not isinstance(raw, str):
        raise ValueError("Kode warna harus berupa teks heksadesimal (contoh: #F1F5F9).")
    cleaned = raw.strip()
    m6 = _HEX6_RE.match(cleaned)
    if m6:
        return f"#{m6.group(1).upper()}"
    m3 = _HEX3_RE.match(cleaned)
    if m3:
        expanded = "".join(ch * 2 for ch in m3.group(1).upper())
        return f"#{expanded}"
    raise ValueError(
        f"Kode warna '{raw}' tidak valid. Gunakan format heksadesimal 6 digit seperti #FEF9C3."
    )


def hex_to_openpyxl_rgb(color: str) -> str:
    """Convert a validated `#RRGGBB` hex color to 6-char uppercase RGB for openpyxl PatternFill."""
    return validate_hex_color(color).lstrip("#")


def get_preferences_path(data_dir: Path | None = None) -> Path:
    base = Path(data_dir) if data_dir is not None else get_data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / PREFERENCES_FILENAME


def load_display_preferences(data_dir: Path | None = None) -> DisplayPreferences:
    """Load display preferences from disk, returning safe defaults if missing or unreadable."""
    path = get_preferences_path(data_dir)
    if not path.is_file():
        return DisplayPreferences()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return DisplayPreferences()
    except (OSError, json.JSONDecodeError):
        return DisplayPreferences()

    highlight = bool(raw.get("highlight_empty_cells", False))
    try:
        color = validate_hex_color(raw.get("empty_cell_color", DEFAULT_EMPTY_CELL_COLOR))
    except ValueError:
        color = DEFAULT_EMPTY_CELL_COLOR

    return DisplayPreferences(
        highlight_empty_cells=highlight,
        empty_cell_color=color,
    )


def save_display_preferences(
    prefs: DisplayPreferences,
    data_dir: Path | None = None,
) -> DisplayPreferences:
    """Atomically persist display preferences to `<data_dir>/display_preferences.json`."""
    validated = DisplayPreferences(
        highlight_empty_cells=bool(prefs.highlight_empty_cells),
        empty_cell_color=validate_hex_color(prefs.empty_cell_color),
    )
    path = get_preferences_path(data_dir)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(validated.to_dict(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    os.replace(tmp_path, path)
    return validated
