"""Safe structured-table reference resolution for workbook formulas."""
from __future__ import annotations

import re
from typing import Any

from .workbook import Workbook, _CELL_ADDRESS

_TABLE_REF = re.compile(
    r"(?P<table>[A-Za-z_][A-Za-z0-9_.]*)\[\[(?P<qualifier>#[A-Za-z ]+)\],\[(?P<column>[^\]]+)\]\]"
    r"|(?P<table_simple>[A-Za-z_][A-Za-z0-9_.]*)\[(?P<column_simple>[^\]]+)\]",
    re.IGNORECASE,
)
_THIS_ROW = re.compile(r"\[@(?:\[(?P<nested>[^\]]+)\]|(?P<plain>[^\]]+))\]", re.IGNORECASE)


def _column_number(value: str) -> int:
    number = 0
    for char in value.upper():
        number = number * 26 + ord(char) - 64
    return number


def _column_letters(number: int) -> str:
    output = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        output = chr(65 + remainder) + output
    return output


def _range_bounds(reference: str) -> tuple[int, int, int, int]:
    parts = reference.split(":")
    if len(parts) == 1:
        parts *= 2
    if len(parts) != 2:
        raise ValueError("invalid table range")
    first = _CELL_ADDRESS.fullmatch(parts[0].replace("$", ""))
    last = _CELL_ADDRESS.fullmatch(parts[1].replace("$", ""))
    if not first or not last:
        raise ValueError("invalid table range")
    return (int(first.group(2)), _column_number(first.group(1)),
            int(last.group(2)), _column_number(last.group(1)))


def _table_for(workbook: Workbook, table_name: str, current_sheet: str | None = None):
    matches = []
    for sheet in workbook.sheets:
        for table in sheet.tables:
            names = {str(table.get("name", "")).casefold(),
                     str(table.get("display_name", "")).casefold()}
            if table_name.casefold() in names:
                matches.append((sheet, table))
    if current_sheet:
        matches.sort(key=lambda item: item[0].name.casefold() != current_sheet.casefold())
    if not matches:
        raise ValueError(f"unknown table: {table_name}")
    return matches[0]


def _column_index(sheet, table: dict[str, Any], column_name: str,
                  first_col: int, last_col: int) -> int:
    cells = {cell.address: cell for cell in sheet.cells}
    header_row = _range_bounds(table["ref"])[0]
    for column in range(first_col, last_col + 1):
        address = f"{_column_letters(column)}{header_row}"
        cell = cells.get(address)
        value = cell.value.get("value") if cell and cell.value else None
        if str(value).casefold() == column_name.casefold():
            return column
    for index, item in enumerate(table.get("columns", []), first_col):
        if str(item.get("name", "")).casefold() == column_name.casefold():
            return index
    raise ValueError(f"unknown table column: {column_name}")


def structured_reference_cells(
    workbook: Workbook,
    *,
    current_sheet: str,
    current_address: str,
    table_name: str | None,
    column_name: str,
    qualifier: str | None = None,
) -> tuple[str, list[str]]:
    if table_name is None:
        sheet = next((item for item in workbook.sheets
                      if item.name.casefold() == current_sheet.casefold()), None)
        if sheet is None:
            raise ValueError(f"unknown worksheet: {current_sheet}")
        current = _CELL_ADDRESS.fullmatch(current_address)
        if not current:
            raise ValueError("invalid current formula cell")
        row = int(current.group(2))
        candidates = []
        for table in sheet.tables:
            first_row, first_col, last_row, last_col = _range_bounds(table["ref"])
            header_count = int(table.get("header_row_count") or 1)
            totals_count = int(table.get("totals_row_count") or 0)
            if first_row + header_count <= row <= last_row - totals_count:
                try:
                    col = _column_index(sheet, table, column_name, first_col, last_col)
                    candidates.append((table, col, first_row, first_row, last_row))
                except ValueError:
                    continue
        if not candidates:
            raise ValueError(f"current-row table column not found: {column_name}")
        table, col, header_row, _, last_row = candidates[0]
        return sheet.name, [f"{_column_letters(col)}{row}"]

    sheet, table = _table_for(workbook, table_name, current_sheet)
    first_row, first_col, last_row, last_col = _range_bounds(table["ref"])
    column = _column_index(sheet, table, column_name, first_col, last_col)
    header_count = int(table.get("header_row_count") or 1)
    totals_count = int(table.get("totals_row_count") or 0)
    data_start = first_row + header_count
    data_end = last_row - totals_count
    scope = (qualifier or "#Data").casefold().replace(" ", "")
    if scope == "#headers":
        start, end = first_row, first_row + header_count - 1
    elif scope == "#totals":
        if totals_count < 1:
            return sheet.name, []
        start, end = last_row - totals_count + 1, last_row
    elif scope == "#all":
        start, end = first_row, last_row
    elif scope == "#thisrow":
        current = _CELL_ADDRESS.fullmatch(current_address)
        if not current:
            raise ValueError("invalid current formula cell")
        start = end = int(current.group(2))
        if start < data_start or start > data_end:
            raise ValueError("current formula cell is outside table data rows")
    elif scope in {"#data", ""}:
        start, end = data_start, data_end
    else:
        raise ValueError(f"unsupported table reference qualifier: {qualifier}")
    if end < start:
        return sheet.name, []
    return sheet.name, [f"{_column_letters(column)}{row}" for row in range(start, end + 1)]


def iter_structured_references(expression: str):
    """Yield (table, qualifier, column, start, end) for supported table syntax."""
    protected = re.sub(r'"(?:[^"]|"")*"', lambda match: " " * len(match.group()), expression)
    matches = []
    for match in _TABLE_REF.finditer(protected):
        matches.append((match.group("table") or match.group("table_simple"),
                        match.group("qualifier"),
                        match.group("column") or match.group("column_simple"),
                        match.start(), match.end()))
    for match in _THIS_ROW.finditer(protected):
        matches.append((None, "#This Row", match.group("nested") or match.group("plain"),
                        match.start(), match.end()))
    yield from sorted(matches, key=lambda item: item[3])
