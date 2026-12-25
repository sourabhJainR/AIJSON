"""Streaming CSV/TSV and safe HTML-table interchange for AIJSON workbooks.

CSV/TSV are intentionally value-only formats: formulas are emitted as inert source
text and layout/style metadata is reported as unsupported rather than silently lost.
"""
from __future__ import annotations

import csv
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterator, TextIO

from .workbook import ConversionIssue, ConversionReport, Sheet, Workbook
from .workbook_ops import append_rows, set_value


def iter_delimited_rows(source: str | Path | TextIO, *, delimiter: str = ",",
                        encoding: str = "utf-8-sig", max_field_size: int = 1_000_000
                        ) -> Iterator[list[str]]:
    """Yield CSV/TSV rows without materializing the input file."""
    if len(delimiter) != 1:
        raise ValueError("delimiter must be exactly one character")
    old_limit = csv.field_size_limit()
    csv.field_size_limit(max_field_size)
    close = False
    try:
        if hasattr(source, "read"):
            stream = source
        else:
            stream = open(source, "r", encoding=encoding, newline="")
            close = True
        try:
            yield from csv.reader(stream, delimiter=delimiter, strict=True)
        finally:
            if close:
                stream.close()
    finally:
        csv.field_size_limit(old_limit)


def read_delimited_workbook(source: str | Path | TextIO, *, delimiter: str = ",",
                            sheet_name: str = "Data", encoding: str = "utf-8-sig",
                            max_rows: int = 1_000_000, max_cells: int = 5_000_000
                            ) -> tuple[Workbook, ConversionReport]:
    """Read CSV/TSV into a sparse workbook with bounded row and cell counts."""
    sheet = Sheet(id="sheet-1", name=sheet_name)
    rows = 0
    cells = 0
    for row in iter_delimited_rows(source, delimiter=delimiter, encoding=encoding):
        rows += 1
        cells += len(row)
        if rows > max_rows or cells > max_cells:
            raise ValueError("delimited input exceeds configured row or cell limit")
        for column, value in enumerate(row, 1):
            if value != "":
                # Import is lossless with respect to CSV text. Formula-looking values
                # remain strings; importing a file never evaluates a formula.
                _set_text(sheet, column, rows, value)
    report = ConversionReport("tsv" if delimiter == "\t" else "csv", "aijson-workbook")
    report.preserved.extend(["cell text", "row and column order"])
    if safe:
        report.preserved.append("formula-leading text exported as inert text")
    else:
        report.unsupported.append(ConversionIssue(
            "CSV_FORMULA_INJECTION_RISK",
            "safe=False permits formula-leading content to be interpreted by spreadsheet applications.",
            source_feature="spreadsheet formula injection"))
    report.unsupported.extend([
        ConversionIssue("DELIMITED_NO_TYPES", "CSV/TSV do not carry cell types; values were retained as text.",
                        source_feature="typed values"),
        ConversionIssue("DELIMITED_NO_LAYOUT", "CSV/TSV cannot represent workbook layout, formulas, styles, or multiple sheets.",
                        source_feature="workbook metadata"),
    ])
    return Workbook(sheets=[sheet]), report


def _set_text(sheet: Sheet, column: int, row: int, value: str) -> None:
    letters = ""
    while column:
        column, remainder = divmod(column - 1, 26)
        letters = chr(65 + remainder) + letters
    set_value(sheet, f"{letters}{row}", value, value_type="string")


def _neutralize_spreadsheet_formula(value: str) -> str:
    """Prefix spreadsheet formula initiators so CSV consumers treat text as text."""
    probe=value.lstrip(" 	\r\n")
    if probe and probe[0] in "=+-@\t\r":
        return "'" + value
    return value


def write_delimited_workbook(workbook: Workbook, target: str | Path | TextIO, *,
                             sheet: str | int = 0, delimiter: str = ",",
                             encoding: str = "utf-8", strict: bool = False,
                             max_cells: int = 5_000_000,
                             safe: bool = True) -> ConversionReport:
    """Write one worksheet as CSV/TSV; neutralize spreadsheet formulas by default.

    Set safe=False only when the destination is trusted and active formulas are intended.
    """
    if len(delimiter) != 1:
        raise ValueError("delimiter must be exactly one character")
    selected = workbook.sheets[sheet] if isinstance(sheet, int) else next(
        (item for item in workbook.sheets if item.name == sheet), None)
    if selected is None:
        raise KeyError(f"worksheet not found: {sheet}")
    coords: dict[tuple[int, int], str] = {}
    max_row = max_col = 0
    for cell in selected.cells:
        import re
        match = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)", cell.address)
        assert match
        col = 0
        for char in match.group(1):
            col = col * 26 + ord(char) - 64
        row = int(match.group(2))
        is_formula = bool(cell.formula)
        is_text = bool(cell.value and cell.value.get("type") == "string")
        if is_formula:
            value = cell.formula.expression
        else:
            value = "" if not cell.value else str(cell.value.get("value", ""))
        if safe and (is_formula or is_text):
            value = _neutralize_spreadsheet_formula(value)
        coords[(row, col)] = value
        max_row, max_col = max(max_row, row), max(max_col, col)
    if max_row * max_col > max_cells:
        raise ValueError("selected worksheet exceeds configured delimited export cell limit")
    report = ConversionReport("aijson-workbook", "tsv" if delimiter == "\t" else "csv")
    report.preserved.extend(["cell text", "row and column order"])
    report.unsupported.extend([
        ConversionIssue("DELIMITED_LAYOUT_DROPPED", "Workbook layout, styles, validations, drawings and additional sheets are not representable.",
                        source_feature="workbook metadata"),
    ])
    if strict and not report.lossless:
        raise ValueError("strict delimited export refuses lossy workbook conversion")
    close = False
    if hasattr(target, "write"):
        stream = target
    else:
        stream = open(target, "w", encoding=encoding, newline="")
        close = True
    try:
        writer = csv.writer(stream, delimiter=delimiter, lineterminator="\n")
        for row in range(1, max_row + 1):
            writer.writerow([coords.get((row, col), "") for col in range(1, max_col + 1)])
    finally:
        if close:
            stream.close()
    return report


class _TableParser(HTMLParser):
    """Extract table cell text only; scripts, styles and attributes are ignored."""
    def __init__(self, *, max_tables: int, max_rows: int, max_cells: int):
        super().__init__(convert_charrefs=True)
        self.max_tables, self.max_rows, self.max_cells = max_tables, max_rows, max_cells
        self.tables: list[list[list[str]]] = []
        self.table: list[list[str]] | None = None
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.total_cells = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag == "table":
            if len(self.tables) >= self.max_tables:
                raise ValueError("HTML input contains too many tables")
            self.table = []
        elif self.table is not None and tag == "tr":
            self.row = []
        elif self.row is not None and tag in {"td", "th"}:
            self.cell = []

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"td", "th"} and self.cell is not None and self.row is not None:
            self.row.append("".join(self.cell).strip())
            self.total_cells += 1
            self.cell = None
            if self.total_cells > self.max_cells:
                raise ValueError("HTML input exceeds configured cell limit")
        elif tag == "tr" and self.row is not None and self.table is not None:
            self.table.append(self.row)
            self.row = None
            if len(self.table) > self.max_rows:
                raise ValueError("HTML table exceeds configured row limit")
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def read_html_tables(source: str | Path | TextIO, *, encoding: str = "utf-8",
                     max_tables: int = 100, max_rows: int = 100_000,
                     max_cells: int = 1_000_000, max_bytes: int = 16 * 1024 * 1024) -> tuple[list[Workbook], ConversionReport]:
    """Import HTML tables as separate workbooks, ignoring active content and attributes."""
    if hasattr(source, "read"):
        html = source.read()
    else:
        html = Path(source).read_text(encoding=encoding)
    if not isinstance(html, str):
        raise TypeError("HTML source must be text")
    if len(html.encode("utf-8")) > max_bytes:
        raise ValueError("HTML input exceeds configured byte limit")
    parser = _TableParser(max_tables=max_tables, max_rows=max_rows, max_cells=max_cells)
    parser.feed(html)
    parser.close()
    books = []
    for index, rows in enumerate(parser.tables, 1):
        sheet = Sheet(id=f"sheet-{index}", name=f"Table{index}")
        append_rows(sheet, rows)
        books.append(Workbook(sheets=[sheet], title=f"HTML table {index}"))
    report = ConversionReport("html", "aijson-workbook")
    report.preserved.append("table cell text and order")
    report.unsupported.extend([
        ConversionIssue("HTML_ACTIVE_CONTENT_IGNORED", "Scripts, styles, links, forms and embedded content are not imported.",
                        source_feature="HTML active content"),
        ConversionIssue("HTML_TABLE_METADATA_IGNORED", "HTML table attributes, spans and CSS presentation are not represented.",
                        source_feature="table metadata"),
    ])
    return books, report


def write_html_table(workbook: Workbook, target: str | Path | TextIO, *,
                     sheet: str | int = 0, encoding: str = "utf-8",
                     max_cells: int = 1_000_000) -> ConversionReport:
    """Export one worksheet as escaped, inert HTML table markup."""
    import html
    selected = workbook.sheets[sheet] if isinstance(sheet, int) else next(
        (item for item in workbook.sheets if item.name == sheet), None)
    if selected is None:
        raise KeyError(f"worksheet not found: {sheet}")
    coords = {}
    max_row = max_col = 0
    import re
    for cell in selected.cells:
        match = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)", cell.address)
        assert match
        col = 0
        for char in match.group(1):
            col = col * 26 + ord(char) - 64
        row = int(match.group(2))
        value = cell.formula.expression if cell.formula else (
            "" if not cell.value else str(cell.value.get("value", "")))
        coords[(row, col)] = value
        max_row, max_col = max(max_row, row), max(max_col, col)
    if max_row * max_col > max_cells:
        raise ValueError("selected worksheet exceeds configured HTML export cell limit")
    parts = ["<table>"]
    for row in range(1, max_row + 1):
        parts.append("<tr>")
        for col in range(1, max_col + 1):
            tag = "th" if row == 1 else "td"
            parts.append(f"<{tag}>{html.escape(coords.get((row, col), ''))}</{tag}>")
        parts.append("</tr>")
    parts.append("</table>")
    output = "\n".join(parts)
    close = False
    if hasattr(target, "write"):
        stream = target
    else:
        stream = open(target, "w", encoding=encoding, newline="")
        close = True
    try:
        stream.write(output)
    finally:
        if close:
            stream.close()
    report = ConversionReport("aijson-workbook", "html")
    report.preserved.append("cell text and order")
    report.unsupported.append(ConversionIssue(
        "HTML_WORKBOOK_FEATURES_DROPPED", "Styles, formulas as executable formulas, layout, drawings and additional sheets are not exported.",
        source_feature="workbook metadata"))
    return report
