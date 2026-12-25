"""Small, dependency-free spreadsheet operations over the canonical workbook model."""
from __future__ import annotations

from typing import Any, Callable, Iterable, Iterator, Mapping

from .models import Document, Record
from .workbook import Cell, Sheet, Workbook, _validate_address


def get_cell(sheet: Sheet, address: str) -> Cell | None:
    """Return a cell by A1 address, or None for an implicit blank cell."""
    normalized = _validate_address(address)
    return next((cell for cell in sheet.cells if cell.address == normalized), None)


def set_value(sheet: Sheet, address: str, value: Any, *, value_type: str | None = None,
              style_id: str | None = None) -> Cell:
    """Set a typed value while retaining existing presentation and cell metadata."""
    normalized = _validate_address(address)
    existing = get_cell(sheet, normalized)
    if style_id is None and existing is not None:
        style_id = existing.style_id
    if value is None and existing is None and style_id is None:
        return Cell(normalized, value={"type": "blank", "value": None})
    if value_type is None:
        if isinstance(value, bool):
            value_type = "boolean"
        elif isinstance(value, (int, float)):
            value_type = "number"
        elif value is None:
            value_type = "blank"
        else:
            value_type = "string"
    replacement = Cell(
        normalized, value={"type": value_type, "value": value}, style_id=style_id,
        hyperlink=existing.hyperlink if existing else None,
        comment=existing.comment if existing else None,
        extensions=dict(existing.extensions) if existing else {},
    )
    if existing is None:
        sheet.cells.append(replacement)
    else:
        sheet.cells[sheet.cells.index(existing)] = replacement
    return replacement


def set_formula(sheet: Sheet, address: str, expression: str, *,
                cached_value: dict[str, Any] | None = None,
                style_id: str | None = None) -> Cell:
    """Set formula source while retaining existing presentation and cell metadata."""
    from .workbook import Formula
    normalized = _validate_address(address)
    existing = get_cell(sheet, normalized)
    if style_id is None and existing is not None:
        style_id = existing.style_id
    replacement = Cell(
        normalized, formula=Formula(expression, cached_value=cached_value),
        style_id=style_id,
        hyperlink=existing.hyperlink if existing else None,
        comment=existing.comment if existing else None,
        extensions=dict(existing.extensions) if existing else {},
    )
    if existing is None:
        sheet.cells.append(replacement)
    else:
        sheet.cells[sheet.cells.index(existing)] = replacement
    return replacement


def _column_number(address: str) -> int:
    column = 0
    for char in address:
        if char.isalpha():
            column = column * 26 + ord(char.upper()) - 64
        else:
            break
    return column


def _parse_range(reference: str) -> tuple[int, int, int, int]:
    parts = reference.split(":")
    if len(parts) == 1:
        parts *= 2
    if len(parts) != 2:
        raise ValueError(f"invalid A1 range: {reference}")
    first, last = map(_validate_address, parts)
    from .workbook import _CELL_ADDRESS
    a, b = _CELL_ADDRESS.fullmatch(first), _CELL_ADDRESS.fullmatch(last)
    assert a and b
    r1, r2 = int(a.group(2)), int(b.group(2))
    c1, c2 = _column_number(first), _column_number(last)
    if r2 < r1 or c2 < c1:
        raise ValueError("range end must not precede range start")
    return r1, c1, r2, c2


def iter_range(sheet: Sheet, reference: str) -> Iterator[list[Cell | None]]:
    """Iterate a rectangular range as rows, returning None for implicit blanks."""
    r1, c1, r2, c2 = _parse_range(reference)
    cells = {cell.address: cell for cell in sheet.cells}
    from .workbook import _CELL_ADDRESS
    for row in range(r1, r2 + 1):
        values: list[Cell | None] = []
        for col in range(c1, c2 + 1):
            n, letters = col, ""
            while n:
                n, rem = divmod(n - 1, 26)
                letters = chr(65 + rem) + letters
            values.append(cells.get(f"{letters}{row}"))
        yield values


def _value(cell: Cell | None) -> Any:
    if cell is None:
        return None
    if cell.formula is not None:
        return cell.formula.cached_value.get("value") if cell.formula.cached_value else None
    return cell.value.get("value") if cell.value else None


def append_rows(sheet: Sheet, rows: Iterable[Iterable[Any]], *,
                start_row: int | None = None) -> int:
    """Append rows into sparse cells and return the first row index written."""
    next_row = start_row or max((int("".join(c for c in cell.address if c.isdigit()))
                                 for cell in sheet.cells), default=0) + 1
    first = next_row
    for row in rows:
        for column, value in enumerate(row, 1):
            letters, n = "", column
            while n:
                n, rem = divmod(n - 1, 26)
                letters = chr(65 + rem) + letters
            if value is not None:
                set_value(sheet, f"{letters}{next_row}", value)
        next_row += 1
    return first


def filter_rows(sheet: Sheet, reference: str,
                predicate: Callable[[list[Any]], bool]) -> list[list[Any]]:
    """Return matching rows from a range; does not mutate the source sheet."""
    return [[_value(cell) for cell in row]
            for row in iter_range(sheet, reference)
            if predicate([_value(cell) for cell in row])]


def sort_rows(sheet: Sheet, reference: str, *, key_column: int = 0,
              reverse: bool = False) -> list[list[Any]]:
    """Return sorted range rows. Sorting is non-mutating and stable."""
    rows = [[_value(cell) for cell in row] for row in iter_range(sheet, reference)]
    if not rows:
        return rows
    if key_column < 0 or key_column >= len(rows[0]):
        raise IndexError("key_column is outside the selected range")
    return sorted(rows, key=lambda row: (row[key_column] is None, row[key_column]),
                  reverse=reverse)


def workbook_from_records(records: Iterable[Mapping[str, Any]], *, sheet_name: str = "Data",
                          headers: list[str] | None = None) -> Workbook:
    """Create a workbook from mappings, writing a header row and sparse typed cells."""
    materialized = [dict(row) for row in records]
    columns = headers or list(dict.fromkeys(key for row in materialized for key in row))
    sheet = Sheet(id="sheet-1", name=sheet_name)
    append_rows(sheet, [columns])
    append_rows(sheet, ([row.get(column) for column in columns] for row in materialized))
    return Workbook(sheets=[sheet])


def workbook_to_records(workbook: Workbook, *, sheet: str | int = 0,
                        header_row: int = 1) -> Document:
    """Read a worksheet as records using the selected row as column names."""
    if isinstance(sheet, int):
        try:
            selected = workbook.sheets[sheet]
        except IndexError as exc:
            raise KeyError(f"worksheet index not found: {sheet}") from exc
    else:
        selected = next((item for item in workbook.sheets if item.name == sheet), None)
        if selected is None:
            raise KeyError(f"worksheet not found: {sheet}")
    cells = {cell.address: cell for cell in selected.cells}
    max_row = max((int("".join(c for c in cell.address if c.isdigit()))
                   for cell in selected.cells), default=0)
    max_col = max((_column_number(cell.address) for cell in selected.cells), default=0)
    def column_name(number: int) -> str:
        out = ""
        while number:
            number, rem = divmod(number - 1, 26)
            out = chr(65 + rem) + out
        return out
    headers = []
    for col in range(1, max_col + 1):
        value = _value(cells.get(f"{column_name(col)}{header_row}"))
        headers.append(str(value) if value not in (None, "") else f"column_{col}")
    records = []
    for row in range(header_row + 1, max_row + 1):
        data = {header: _value(cells.get(f"{column_name(col)}{row}"))
                for col, header in enumerate(headers, 1)}
        if any(value is not None for value in data.values()):
            records.append(Record(data, id=str(len(records) + 1)))
    return Document(records=records, metadata={"source_format": "aijson-workbook",
                                               "sheet": selected.name})
