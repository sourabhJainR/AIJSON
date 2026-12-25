"""Sparse, bounded ODS adapter. Unsupported ODF features are reported explicitly."""
from pathlib import Path
import re
from .workbook import Cell, ConversionIssue, ConversionReport, Sheet, Workbook

_MAX_ROWS = 1_048_576
_MAX_COLUMNS = 16_384


def _imports():
    try:
        from odf.opendocument import load, OpenDocumentSpreadsheet
        from odf.table import Table, TableRow, TableCell
        from odf.text import P
        from odf.teletype import extractText
        return load, OpenDocumentSpreadsheet, Table, TableRow, TableCell, P, extractText
    except ImportError as exc:
        raise ImportError("ODS support requires pip install aijson[ods]") from exc


def _address(row, column):
    letters = ""
    while column:
        column, rem = divmod(column - 1, 26)
        letters = chr(65 + rem) + letters
    return f"{letters}{row}"


def _column_number(address):
    match = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)", address)
    if not match:
        raise ValueError(f"invalid cell address: {address!r}")
    column = 0
    for char in match.group(1):
        column = column * 26 + ord(char) - 64
    row = int(match.group(2))
    if column > _MAX_COLUMNS or row > _MAX_ROWS:
        raise ValueError(f"cell address exceeds worksheet limits: {address}")
    return row, column


def from_ods(source, *, max_cells=5_000_000):
    if not isinstance(max_cells, int) or max_cells < 1:
        raise ValueError("max_cells must be a positive integer")
    load, _, Table, Row, CellNode, P, extractText = _imports()
    doc = load(str(source))
    sheets = []
    report = ConversionReport("ods", "aijson-workbook")
    for si, table in enumerate(doc.spreadsheet.getElementsByType(Table)):
        cells = []
        row_index = 0
        for row in table.getElementsByType(Row):
            row_repeat = max(1, int(row.getAttribute("numberrowsrepeated") or 1))
            col_nodes = row.getElementsByType(CellNode)
            for row_offset in range(row_repeat):
                actual_row = row_index + row_offset + 1
                if actual_row > _MAX_ROWS:
                    raise ValueError("ODS worksheet exceeds row limit")
                column_index = 0
                for node in col_nodes:
                    repeat = max(1, int(node.getAttribute("numbercolumnsrepeated") or 1))
                    typ = node.getAttribute("valuetype")
                    value = None
                    if typ == "string":
                        value = {"type": "string", "value": "\\n".join(
                            extractText(x) for x in node.getElementsByType(P))}
                    elif typ in {"float", "currency", "percentage"}:
                        value = {"type": "number", "value": float(node.getAttribute("value") or 0)}
                    elif typ == "boolean":
                        value = {"type": "boolean", "value": node.getAttribute("booleanvalue") == "true"}
                    elif typ == "date":
                        value = {"type": "datetime", "value": node.getAttribute("datevalue")}
                    if value is not None:
                        if column_index + repeat > _MAX_COLUMNS:
                            raise ValueError("ODS worksheet exceeds column limit")
                        if len(cells) + repeat > max_cells:
                            raise ValueError("ODS worksheet exceeds cell limit")
                        for offset in range(repeat):
                            cells.append(Cell(_address(actual_row, column_index + offset + 1), value=dict(value)))
                    column_index += repeat
            row_index += row_repeat
        sheets.append(Sheet(id=f"sheet-{si+1}", name=(table.getAttribute("name") or f"Sheet{si+1}")[:31],
                            cells=cells))
    report.preserved.extend(["worksheet names", "typed scalar values", "repeated row and column values"])
    report.unsupported.append(ConversionIssue(
        "ODS_FEATURES_PARTIAL",
        "Styles, formulas, merged ranges, charts, validations and advanced layout are not fully mapped.",
        source_feature="ODS advanced features"))
    return Workbook(sheets=sheets, title=Path(source).stem), report


def to_ods(workbook, target, *, max_cells=5_000_000):
    if not isinstance(max_cells, int) or max_cells < 1:
        raise ValueError("max_cells must be a positive integer")
    _, Create, Table, Row, CellNode, P, _ = _imports()
    doc = Create()
    report = ConversionReport("aijson-workbook", "ods")
    for sheet in workbook.sheets:
        table = Table(name=sheet.name[:31])
        rows = {}
        for cell in sheet.cells:
            row_num, col_num = _column_number(cell.address)
            rows.setdefault(row_num, {})[col_num] = cell
        if len(sheet.cells) > max_cells:
            raise ValueError(f"worksheet {sheet.name!r} exceeds ODS cell limit")
        previous_row = 0
        for row_num in sorted(rows):
            gap = row_num - previous_row - 1
            if gap:
                empty_rows = Row()
                empty_rows.setAttribute("numberrowsrepeated", str(gap))
                table.addElement(empty_rows)
            row_node = Row()
            previous_col = 0
            for col_num, cell in sorted(rows[row_num].items()):
                col_gap = col_num - previous_col - 1
                if col_gap:
                    empty_cells = CellNode()
                    empty_cells.setAttribute("numbercolumnsrepeated", str(col_gap))
                    row_node.addElement(empty_cells)
                node = CellNode()
                if cell.formula:
                    node.setAttribute("formula", cell.formula.expression)
                    report.unsupported.append(ConversionIssue(
                        "ODS_FORMULA_EXPORT_PARTIAL", "Formula syntax is passed through without recalculation.",
                        path=f"{sheet.name}!{cell.address}"))
                elif cell.value:
                    kind, value = cell.value.get("type"), cell.value.get("value")
                    if kind == "number":
                        node.setAttribute("valuetype", "float")
                        node.setAttribute("value", str(value))
                    elif kind == "boolean":
                        node.setAttribute("valuetype", "boolean")
                        node.setAttribute("booleanvalue", "true" if value else "false")
                    elif kind == "string":
                        node.setAttribute("valuetype", "string")
                        node.addElement(P(text=str(value)))
                    elif kind == "datetime":
                        node.setAttribute("valuetype", "date")
                        node.setAttribute("datevalue", str(value))
                    else:
                        report.dropped.append(ConversionIssue(
                            "CELL_TYPE_NOT_MAPPED", f"Cell type {kind!r} is not supported by ODS export.",
                            path=f"{sheet.name}!{cell.address}"))
                row_node.addElement(node)
                previous_col = col_num
            table.addElement(row_node)
            previous_row = row_num
        doc.spreadsheet.addElement(table)
    doc.save(str(target))
    report.preserved.extend(["worksheet names", "sparse cell coordinates", "scalar values", "date values"])
    report.unsupported.append(ConversionIssue(
        "ODS_LAYOUT_PARTIAL", "Styles, hidden dimensions, merges, charts and validations are not exported.",
        source_feature="ODS presentation features"))
    return report
