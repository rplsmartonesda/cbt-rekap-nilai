"""Create a data-free style reference from the school's latest master workbook.

Usage: python packaging/make_school_template.py <master.xlsx>
Only headers and formatting are retained; every student value is removed.
"""

from __future__ import annotations

import sys
from copy import copy
from pathlib import Path

import openpyxl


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
        if src.title not in ("KELAS X", "KELAS XI", "KELAS XII"):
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
    out = Path(__file__).resolve().parents[1] / "backend" / "app" / "assets" / "school_master_style.xlsx"
    out.parent.mkdir(parents=True, exist_ok=True)
    target.save(out)
    target.close()
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python packaging/make_school_template.py <master.xlsx>")
    print(main(Path(sys.argv[1])))
