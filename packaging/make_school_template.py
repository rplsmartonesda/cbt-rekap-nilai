"""Create a data-free style reference from the school's latest master workbook.

Usage: python packaging/make_school_template.py [--tu] <workbook.xlsx>
Only headers and formatting are retained; every student value is removed.
"""

from __future__ import annotations

import sys
from collections import Counter
from copy import copy
from pathlib import Path

import openpyxl

ASSET_DIR = Path(__file__).resolve().parents[1] / "backend" / "app" / "assets"
GRADE_SHEETS = ("KELAS X", "KELAS XI", "KELAS XII")


def copy_style(source_cell, target_cell) -> None:
    target_cell.font = copy(source_cell.font)
    target_cell.fill = copy(source_cell.fill)
    target_cell.border = copy(source_cell.border)
    target_cell.alignment = copy(source_cell.alignment)
    target_cell.protection = copy(source_cell.protection)
    target_cell.number_format = source_cell.number_format


def main(source_path: Path) -> Path:
    source = openpyxl.load_workbook(source_path, read_only=False, data_only=False)
    target = openpyxl.Workbook()
    target.remove(target.active)
    target.loaded_theme = source.loaded_theme

    for src in source:
        if src.title not in GRADE_SHEETS:
            continue
        dest = target.create_sheet(src.title)
        subject_end = max(
            (cell.column for cell in src[2] if cell.column >= 5 and cell.value is not None),
            default=4,
        )
        header_end = max(subject_end, max((m.max_col for m in src.merged_cells.ranges if m.min_row == 1), default=4))
        for row in src.iter_rows(min_row=1, max_row=2, max_col=header_end):
            for cell in row:
                copied = dest.cell(cell.row, cell.column, cell.value)
                if cell.has_style:
                    copy_style(cell, copied)

        for merged in src.merged_cells.ranges:
            if merged.min_row <= 2:
                dest.merge_cells(str(merged))

        # Preserve each original row's formatting without copying student data.
        for row in src.iter_rows(min_row=3, max_row=src.max_row, max_col=subject_end):
            for cell in row:
                if cell.has_style:
                    copy_style(cell, dest.cell(cell.row, cell.column))
            if src.row_dimensions[row[0].row].height is not None:
                dest.row_dimensions[row[0].row].height = src.row_dimensions[row[0].row].height

        # Two extra rows hold score/blank donors for new rows or changed states.
        score_donor_row = src.max_row + 1
        blank_donor_row = src.max_row + 2
        fallback_blank = next(
            (cell for row in src.iter_rows(min_row=3, min_col=5, max_col=subject_end)
             for cell in row if cell.value is None and cell.fill.patternType == "solid"),
            None,
        )
        for col in range(1, subject_end + 1):
            scored = next(
                (src.cell(row, col) for row in range(3, src.max_row + 1)
                 if src.cell(row, col).value is not None),
                src.cell(3, col),
            )
            if scored.has_style:
                copy_style(scored, dest.cell(score_donor_row, col))
            blank = next(
                (src.cell(row, col) for row in range(3, src.max_row + 1)
                 if src.cell(row, col).value is None and src.cell(row, col).fill.patternType == "solid"),
                fallback_blank,
            )
            if blank is not None and blank.has_style:
                copy_style(blank, dest.cell(blank_donor_row, col))

        for key, dimension in src.column_dimensions.items():
            if openpyxl.utils.column_index_from_string(key) <= header_end:
                target_dimension = dest.column_dimensions[key]
                target_dimension.width = dimension.width
                target_dimension.hidden = dimension.hidden
                target_dimension.bestFit = dimension.bestFit
        dest.row_dimensions[1].height = src.row_dimensions[1].height
        dest.row_dimensions[2].height = src.row_dimensions[2].height
        dest.freeze_panes = "E3"
        dest.sheet_format.defaultRowHeight = src.sheet_format.defaultRowHeight

    source.close()
    out = ASSET_DIR / "school_master_style.xlsx"
    out.parent.mkdir(parents=True, exist_ok=True)
    target.save(out)
    target.close()
    return out


def _common_style(cells):
    cells = list(cells)
    if not cells:
        return None
    style_id = Counter(cell.style_id for cell in cells).most_common(1)[0][0]
    return next(cell for cell in cells if cell.style_id == style_id)


def make_tu_template(source_path: Path) -> Path:
    """Keep only the report layout and representative styles for each cell state."""
    source = openpyxl.load_workbook(source_path)
    target = openpyxl.Workbook()
    target.remove(target.active)
    target.loaded_theme = source.loaded_theme
    for title in GRADE_SHEETS:
        src = source[title]
        dest = target.create_sheet(title)
        last_subject = max(cell.column for cell in src[2][4:] if cell.value and cell.value != "JUMLAH")
        total_col = last_subject + 1
        for row in src.iter_rows(max_row=2, max_col=total_col):
            for cell in row:
                dest_cell = dest.cell(cell.row, cell.column)
                if cell.data_type == "s":
                    dest_cell.value = cell.value
                    dest_cell.data_type = "s"
                copy_style(cell, dest_cell)
        for merged in src.merged_cells.ranges:
            if merged.max_row <= 2:
                dest.merge_cells(str(merged))
        for key, dimension in src.column_dimensions.items():
            new_dimension = dest.column_dimensions[key]
            new_dimension.width = dimension.width
            new_dimension.min = dimension.min
            new_dimension.max = dimension.max
            new_dimension.hidden = dimension.hidden
        dest.sheet_format = copy(src.sheet_format)
        dest.sheet_view.zoomScale = src.sheet_view.zoomScale
        dest.sheet_view.zoomScaleNormal = src.sheet_view.zoomScaleNormal
        dest.sheet_view.showGridLines = src.sheet_view.showGridLines

        def is_gray(cell):
            color = cell.fill.fgColor
            return cell.fill.patternType == "solid" and (
                (color.type == "rgb" and color.rgb.endswith("CBD5E1")) or
                (color.type == "theme" and color.theme == 2)
            )

        all_subject_cells = [cell for row in src.iter_rows(min_row=3, max_row=src.max_row - 1, min_col=5, max_col=last_subject) for cell in row]
        states = (
            lambda cell: cell.value is None and cell.fill.patternType is None,
            is_gray,
            lambda cell: cell.value == 1,
        )
        for row_index, fits in enumerate(states, start=3):
            fallback = _common_style(cell for cell in all_subject_cells if fits(cell))
            for col in range(1, total_col + 1):
                donor = src.cell(3, col)
                if 5 <= col <= last_subject:
                    donor = _common_style(
                        src.cell(row, col) for row in range(3, src.max_row) if fits(src.cell(row, col))
                    ) or fallback or donor
                copy_style(donor, dest.cell(row_index, col))
        for col in range(1, total_col + 1):
            copy_style(src.cell(src.max_row, col), dest.cell(6, col))
        for row in range(1, 4):
            dest.row_dimensions[row].height = src.row_dimensions[row].height
        dest.row_dimensions[6].height = src.row_dimensions[src.max_row].height

    source.close()
    out = ASSET_DIR / "tu_report_style.xlsx"
    out.parent.mkdir(parents=True, exist_ok=True)
    target.save(out)
    target.close()
    return out


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--tu":
        print(make_tu_template(Path(sys.argv[2])))
    elif len(sys.argv) == 2:
        print(main(Path(sys.argv[1])))
    else:
        raise SystemExit("Usage: python packaging/make_school_template.py [--tu] <workbook.xlsx>")
