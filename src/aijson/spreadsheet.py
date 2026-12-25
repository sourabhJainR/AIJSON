"""Sparse spreadsheet layout metadata and safe formula lineage helpers.

Only non-default properties are serialized. Empty/default layout therefore costs zero
bytes in AIJSON. Formula expressions remain inert; dependency extraction is lexical.
"""
from __future__ import annotations

import json
import re
from typing import Any

_CELL_REF = re.compile(r"(?<![A-Z0-9_])(?:(?:'((?:[^']|'')+)'|([A-Za-z_][A-Za-z0-9_.]*))!)?(\$?[A-Z]{1,3}\$?[1-9][0-9]*)(?![A-Z0-9_])(?!\\s*\\()", re.I)


def formula_dependencies(formulas: dict[str, str]) -> dict[str, list[str]]:
    """Return direct cell references for each formula, excluding quoted string literals."""
    result: dict[str, list[str]] = {}
    for address, expression in formulas.items():
        # Excel escapes a quote inside a string as a doubled quote.
        stripped = re.sub(r'"(?:[^"]|"")*"', '""', expression)
        refs = []
        for match in _CELL_REF.finditer(stripped):
            quoted_sheet, plain_sheet, cell = match.groups()
            sheet = quoted_sheet or plain_sheet
            reference = ((sheet.replace("''", "'") + "!") if sheet else "") + cell.replace("$", "").upper()
            if reference not in refs:
                refs.append(reference)
        result[address] = refs
    return result


def capture_layout(ws: Any, *, header_row: int, headers: list[str]) -> dict[str, Any]:
    """Capture only non-default worksheet properties, retaining original coordinates."""
    data_rows = [row for row in range(header_row + 1, ws.max_row + 1)
                 if any(ws.cell(row, col).value is not None
                        for col in range(1, max(ws.max_column, 1) + 1))]
    layout: dict[str, Any] = {
        "title": ws.title,
        "header_row": header_row,
        "headers": headers,
    }
    # The common contiguous case needs no row-index map at all.
    if data_rows and data_rows != list(range(header_row + 1, header_row + 1 + len(data_rows))):
        layout["record_rows"] = {str(row): row for row in data_rows}
    rows = {}
    for index, dim in ws.row_dimensions.items():
        item = {}
        if dim.hidden:
            item["hidden"] = True
        if dim.height is not None:
            item["height"] = dim.height
        if dim.outlineLevel:
            item["outline"] = dim.outlineLevel
        if dim.collapsed:
            item["collapsed"] = True
        if item:
            rows[str(index)] = item
    if rows:
        layout["rows"] = rows
    columns = {}
    for key, dim in ws.column_dimensions.items():
        item = {}
        if dim.hidden:
            item["hidden"] = True
        if dim.width is not None and dim.width != 13.0:
            item["width"] = dim.width
        if dim.outlineLevel:
            item["outline"] = dim.outlineLevel
        if dim.collapsed:
            item["collapsed"] = True
        if item:
            columns[key] = item
    if columns:
        layout["columns"] = columns
    merged = [str(item) for item in ws.merged_cells.ranges]
    if merged:
        layout["merged"] = merged
    if ws.freeze_panes:
        layout["freeze"] = str(ws.freeze_panes)
    if ws.sheet_view.showGridLines is False:
        layout["gridlines"] = False
    if ws.sheet_view.zoomScale != 100:
        layout["zoom"] = ws.sheet_view.zoomScale
    if ws.sheet_state != "visible":
        layout["state"] = ws.sheet_state
    if ws.sheet_properties.pageSetUpPr and ws.sheet_properties.pageSetUpPr.fitToPage:
        layout["fit_to_page"] = True
    return layout


def apply_layout(ws: Any, layout: dict[str, Any]) -> None:
    """Restore sparse layout metadata onto a newly created worksheet."""
    for index, props in layout.get("rows", {}).items():
        dim = ws.row_dimensions[int(index)]
        dim.hidden = bool(props.get("hidden", False))
        if "height" in props:
            dim.height = props["height"]
        if "outline" in props:
            dim.outlineLevel = int(props["outline"])
        dim.collapsed = bool(props.get("collapsed", False))
    for key, props in layout.get("columns", {}).items():
        dim = ws.column_dimensions[key]
        dim.hidden = bool(props.get("hidden", False))
        if "width" in props:
            dim.width = props["width"]
        if "outline" in props:
            dim.outlineLevel = int(props["outline"])
        dim.collapsed = bool(props.get("collapsed", False))
    for cell_range in layout.get("merged", []):
        ws.merge_cells(cell_range)
    if layout.get("freeze"):
        ws.freeze_panes = layout["freeze"]
    if "gridlines" in layout:
        ws.sheet_view.showGridLines = layout["gridlines"]
    if layout.get("zoom") is not None:
        ws.sheet_view.zoomScale = int(layout["zoom"])
    if layout.get("state") in {"hidden", "veryHidden"} and len(ws.parent.worksheets) > 1:
        ws.sheet_state = layout["state"]


def estimate_layout_tokens(layout: dict[str, Any], *, model: str | None = None) -> dict[str, Any]:
    """Measure serialized layout cost; use tiktoken when available, otherwise report estimate."""
    payload = json.dumps(layout, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    try:
        import tiktoken
        encoding = tiktoken.encoding_for_model(model) if model else tiktoken.get_encoding("cl100k_base")
        return {"tokens": len(encoding.encode(payload)), "method": "tiktoken",
                "encoding": encoding.name, "bytes": len(payload.encode("utf-8"))}
    except (ImportError, KeyError):
        size = len(payload.encode("utf-8"))
        return {"tokens": max(1, (size + 3) // 4) if size else 0,
                "method": "bytes_div_4_estimate", "bytes": size}
