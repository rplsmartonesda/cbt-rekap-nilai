"""Saved spreadsheet presentation shared by recap and Excel export."""

from __future__ import annotations

import sqlite3
from copy import copy
from typing import Any

from openpyxl.styles import PatternFill


STYLE_FIELDS = ("background_color", "text_color", "bold")


def _style(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "background_color": row["background_color"],
        "text_color": row["text_color"],
        "bold": bool(row["bold"]) if row["bold"] is not None else None,
    }


def load_grade_styles(conn: sqlite3.Connection, session_id: int, grade_level: str) -> dict[str, dict]:
    """Return row, column, and cell overrides for one grade."""
    row_styles = {
        str(row["student_id"]): _style(row)
        for row in conn.execute(
            "SELECT rs.* FROM recap_row_styles rs JOIN students st ON st.id = rs.student_id "
            "WHERE rs.session_id = ? AND st.grade_level = ?",
            (session_id, grade_level),
        ).fetchall()
    }
    column_styles = {
        str(row["subject_id"]): _style(row)
        for row in conn.execute(
            "SELECT cs.* FROM recap_column_styles cs JOIN subjects sb ON sb.id = cs.subject_id "
            "WHERE cs.session_id = ? AND sb.grade_level = ?",
            (session_id, grade_level),
        ).fetchall()
    }
    cell_styles = {
        f"{row['student_id']}:{row['subject_id']}": _style(row)
        for row in conn.execute(
            "SELECT cs.* FROM recap_cell_styles cs "
            "JOIN students st ON st.id = cs.student_id "
            "JOIN subjects sb ON sb.id = cs.subject_id "
            "WHERE cs.session_id = ? AND st.grade_level = ? AND sb.grade_level = ?",
            (session_id, grade_level, grade_level),
        ).fetchall()
    }
    return {"rows": row_styles, "columns": column_styles, "cells": cell_styles}


def effective_style(styles: dict[str, dict], student_id: int | None, subject_id: int | None) -> dict[str, Any]:
    """Cell takes precedence over row, which takes precedence over column."""
    result: dict[str, Any] = {}
    sources = [
        styles["columns"].get(str(subject_id)) if subject_id is not None else None,
        styles["rows"].get(str(student_id)) if student_id is not None else None,
        styles["cells"].get(f"{student_id}:{subject_id}") if student_id is not None and subject_id is not None else None,
    ]
    for source in sources:
        if source:
            result.update({key: value for key, value in source.items() if value is not None})
    if result.get("background_color") and not result.get("text_color"):
        color = result["background_color"].lstrip("#")
        red, green, blue = (int(color[index:index + 2], 16) for index in (0, 2, 4))
        if (0.299 * red + 0.587 * green + 0.114 * blue) / 255 < 0.52:
            result["text_color"] = "#FFFFFF"
    return result


def apply_excel_style(cell, style: dict[str, Any]) -> None:
    """Apply only saved overrides, retaining school template borders and alignment."""
    if style.get("background_color"):
        rgb = "FF" + style["background_color"].lstrip("#")
        cell.fill = PatternFill(fill_type="solid", start_color=rgb, end_color=rgb)
    if style.get("text_color") or style.get("bold") is not None:
        font = copy(cell.font)
        if style.get("text_color"):
            font.color = "FF" + style["text_color"].lstrip("#")
        if style.get("bold") is not None:
            font.bold = style["bold"]
        cell.font = font
