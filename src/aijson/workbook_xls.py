"""Optional legacy Excel BIFF8 (.xls) workbook adapter.

The adapter is intentionally value-oriented. Formula source, advanced styles, drawings,
macros and other unsupported BIFF records are disclosed in the conversion report.
"""
from __future__ import annotations

from pathlib import Path

from .workbook import Cell, ConversionIssue, ConversionReport, Sheet, Workbook


def _xlrd():
    try:
        import xlrd
    except ImportError as exc:
        raise ImportError("legacy XLS import requires: pip install aijson[xls]") from exc
    return xlrd


def _xlwt():
    try:
        import xlwt
    except ImportError as exc:
        raise ImportError("legacy XLS export requires: pip install aijson[xls]") from exc
    return xlwt


def from_xls(source: str | Path, *, max_cells: int = 2_000_000):
    """Read a BIFF8 workbook with explicit limits and conversion-loss reporting."""
    xlrd = _xlrd()
    if max_cells < 1:
        raise ValueError("max_cells must be positive")
    book = xlrd.open_workbook(str(source), on_demand=True)
    report = ConversionReport("xls", "aijson-workbook")
    sheets = []
    try:
        for index, source_sheet in enumerate(book.sheets()):
            if source_sheet.nrows * source_sheet.ncols > max_cells:
                raise ValueError(f"worksheet {source_sheet.name!r} exceeds configured cell limit")
            cells = []
            for row_index in range(source_sheet.nrows):
                for col_index in range(source_sheet.ncols):
                    item = source_sheet.cell(row_index, col_index)
                    if item.ctype == xlrd.XL_CELL_EMPTY:
                        continue
                    address = f"{_column_name(col_index + 1)}{row_index + 1}"
                    if item.ctype == xlrd.XL_CELL_TEXT:
                        value = {"type": "string", "value": item.value}
                    elif item.ctype == xlrd.XL_CELL_NUMBER:
                        value = {"type": "number", "value": item.value}
                    elif item.ctype == xlrd.XL_CELL_DATE:
                        value = {"type": "datetime", "value": xlrd.xldate.xldate_as_datetime(
                            item.value, book.datemode).isoformat()}
                    elif item.ctype == xlrd.XL_CELL_BOOLEAN:
                        value = {"type": "boolean", "value": bool(item.value)}
                    elif item.ctype == xlrd.XL_CELL_ERROR:
                        value = {"type": "error", "value": xlrd.error_text_from_code.get(
                            item.value, "#VALUE!")}
                    else:
                        continue
                    cells.append(Cell(address, value=value))
            sheets.append(Sheet(id=f"sheet-{index + 1}",
                                name=_safe_sheet_name(source_sheet.name, index + 1),
                                cells=cells))
    finally:
        book.release_resources()
    report.preserved.extend(["worksheet names", "scalar values", "worksheet order"])
    report.unsupported.extend([
        ConversionIssue("XLS_FORMULAS_UNAVAILABLE",
                        "The reader exposes cached cell values, not formula source expressions.",
                        source_feature="formula source"),
        ConversionIssue("XLS_PRESENTATION_PARTIAL",
                        "Styles, merged cells, validation, drawings, pivots and macros are not mapped.",
                        source_feature="workbook presentation"),
    ])
    return Workbook(sheets=sheets, title=Path(source).stem), report


def to_xls(workbook: Workbook, target: str | Path, *, strict: bool = False,
           max_cells: int = 2_000_000):
    """Write scalar cell values to BIFF8; refuse lossy output in strict mode."""
    xlwt = _xlwt()
    if max_cells < 1:
        raise ValueError("max_cells must be positive")
    report = ConversionReport("aijson-workbook", "xls")
    if len(workbook.sheets) > 255:
        raise ValueError("BIFF8 supports at most 255 worksheets")
    output = xlwt.Workbook()
    for sheet_index, sheet in enumerate(workbook.sheets, 1):
        cells = {}
        max_row = max_col = 0
        for cell in sheet.cells:
            import re
            match = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)", cell.address)
            assert match
            col = 0
            for char in match.group(1):
                col = col * 26 + ord(char) - 64
            row = int(match.group(2))
            if row > 65_536 or col > 256:
                raise ValueError(f"cell {sheet.name}!{cell.address} exceeds BIFF8 worksheet limits")
            cells[(row - 1, col - 1)] = cell
            max_row, max_col = max(max_row, row), max(max_col, col)
        if max_row * max_col > max_cells:
            raise ValueError(f"worksheet {sheet.name!r} exceeds configured cell limit")
        target_sheet = output.add_sheet(_safe_sheet_name(sheet.name, sheet_index))
        for (row, col), cell in cells.items():
            if cell.formula is not None:
                target_sheet.write(row, col, cell.formula.expression)
                report.unsupported.append(ConversionIssue(
                    "XLS_FORMULA_WRITTEN_AS_TEXT",
                    "Formula source was written as inert text because safe BIFF formula generation is not supported.",
                    path=f"{sheet.name}!{cell.address}", source_feature="formula"))
                continue
            value = cell.value or {}
            kind, raw = value.get("type"), value.get("value")
            if kind == "error":
                target_sheet.write(row, col, str(raw))
                report.transformed.append(f"{sheet.name}!{cell.address}: error stored as text")
            elif kind in {"string", "number", "boolean"}:
                target_sheet.write(row, col, raw)
            elif kind in {"date", "datetime"}:
                target_sheet.write(row, col, str(raw))
                report.transformed.append(f"{sheet.name}!{cell.address}: date stored as ISO text")
            elif kind == "blank":
                continue
            else:
                report.unsupported.append(ConversionIssue(
                    "XLS_CELL_TYPE_UNSUPPORTED", f"Cell type {kind!r} is not mapped.",
                    path=f"{sheet.name}!{cell.address}", source_feature="cell value"))
        if sheet.visibility != "visible":
            report.unsupported.append(ConversionIssue(
                "XLS_SHEET_VISIBILITY_UNMAPPED", "Sheet visibility is not preserved by this adapter.",
                path=sheet.name, source_feature="sheet visibility"))
    report.preserved.extend(["worksheet order", "scalar strings, numbers and booleans"])
    report.unsupported.append(ConversionIssue(
        "XLS_PRESENTATION_DROPPED",
        "Styles, formulas, merged ranges, validations, drawings and workbook metadata are not exported.",
        source_feature="workbook presentation"))
    if strict and not report.lossless:
        raise ValueError("strict XLS export refuses lossy workbook conversion")
    output.save(str(target))
    return report


def _column_name(number: int) -> str:
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _safe_sheet_name(name: str, index: int) -> str:
    cleaned = "".join("_" if char in "[]:*?/\\" else char for char in name)[:31].strip("'")
    return cleaned or f"Sheet{index}"
