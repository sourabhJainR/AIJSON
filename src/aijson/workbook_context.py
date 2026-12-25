"""AI-oriented, compact workbook context and formula lineage.

This module builds a read-only semantic projection for model prompts and renderers.
It never evaluates formulas or mutates the source workbook.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Iterable

from .workbook import Workbook, _CELL_ADDRESS, _address_sort_key

_CELL_REFERENCE = re.compile(
    r"(?<![A-Za-z0-9_.])(?:(?:'((?:[^']|'')+)'|([A-Za-z_][A-Za-z0-9_.]*))!)?"
    r"(\$?[A-Z]{1,3}\$?[1-9][0-9]*)(?::(\$?[A-Z]{1,3}\$?[1-9][0-9]*))?"
    r"(?![A-Za-z0-9_])(?!\s*\()",
    re.IGNORECASE,
)
_STRING_LITERAL = re.compile(r'"(?:[^"]|"")*"')


def _column_number(letters: str) -> int:
    result = 0
    for char in letters.replace("$", "").upper():
        result = result * 26 + ord(char) - 64
    return result


def _column_letters(number: int) -> str:
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _canonical_cell(address: str) -> str:
    match = _CELL_ADDRESS.fullmatch(address.replace("$", ""))
    if not match:
        raise ValueError(f"invalid A1 cell address: {address!r}")
    return f"{match.group(1).upper()}{int(match.group(2))}"


def _expand_range(reference: str, limit: int) -> list[str] | None:
    if ":" not in reference:
        return [reference]
    sheet, cells = reference.rsplit("!", 1)
    first, last = cells.split(":", 1)
    a = _CELL_ADDRESS.fullmatch(first.replace("$", ""))
    b = _CELL_ADDRESS.fullmatch(last.replace("$", ""))
    if not a or not b:
        return None
    r1, r2 = int(a.group(2)), int(b.group(2))
    c1, c2 = _column_number(a.group(1)), _column_number(b.group(1))
    count = (r2 - r1 + 1) * (c2 - c1 + 1)
    if r2 < r1 or c2 < c1 or count > limit:
        return None
    prefix = sheet + "!"
    return [f"{prefix}{_column_letters(col)}{row}"
            for row in range(r1, r2 + 1) for col in range(c1, c2 + 1)]


def _formula_references(expression: str, current_sheet: str) -> list[str]:
    source = _STRING_LITERAL.sub('""', expression)
    references: list[str] = []
    for match in _CELL_REFERENCE.finditer(source):
        quoted_sheet, plain_sheet, first, last = match.groups()
        sheet = (quoted_sheet or plain_sheet or current_sheet).replace("''", "'")
        start = _canonical_cell(first)
        end = _canonical_cell(last) if last else None
        reference = f"{sheet}!{start}" + (f":{end}" if end else "")
        if reference not in references:
            references.append(reference)
    return references


def build_formula_graph(
    workbook: Workbook,
    *,
    expand_ranges: bool = True,
    max_range_cells: int = 10_000,
) -> dict[str, Any]:
    """Build a deterministic cross-sheet dependency graph from inert formula text."""
    if max_range_cells < 1:
        raise ValueError("max_range_cells must be positive")
    formulas: dict[str, tuple[str, str]] = {}
    for sheet in workbook.sheets:
        for cell in sheet.cells:
            if cell.formula is not None:
                formulas[f"{sheet.name}!{cell.address}"] = (sheet.name, cell.formula.expression)

    dependencies: dict[str, list[str]] = {}
    dependents: dict[str, list[str]] = {}
    unexpanded_ranges: list[dict[str, str]] = []
    formula_nodes = set(formulas)

    for node, (sheet_name, expression) in sorted(formulas.items()):
        refs = _formula_references(expression, sheet_name)
        resolved: list[str] = []
        for reference in refs:
            expanded = _expand_range(reference, max_range_cells) if expand_ranges else None
            if expanded is None:
                resolved.append(reference)
                if ":" in reference:
                    unexpanded_ranges.append({"formula": node, "range": reference})
            else:
                resolved.extend(expanded)
        dependencies[node] = list(dict.fromkeys(resolved))
        for reference in dependencies[node]:
            dependents.setdefault(reference, []).append(node)

    adjacency = {
        node: [ref for ref in refs if ref in formula_nodes]
        for node, refs in dependencies.items()
    }
    visiting: list[str] = []
    visited: set[str] = set()
    cycles: list[list[str]] = []

    def visit(node: str) -> None:
        if node in visiting:
            cycle = visiting[visiting.index(node):] + [node]
            if cycle not in cycles:
                cycles.append(cycle)
            return
        if node in visited:
            return
        visiting.append(node)
        for dependency in adjacency.get(node, []):
            visit(dependency)
        visiting.pop()
        visited.add(node)

    for node in sorted(adjacency):
        visit(node)

    return {
        "dependencies": dependencies,
        "dependents": {key: sorted(value) for key, value in sorted(dependents.items())},
        "cycles": cycles,
        "unexpanded_ranges": unexpanded_ranges,
    }


def _hidden_rows(sheet: Any) -> set[int]:
    rows = sheet.dimensions.get("row_dimensions", {})
    return {int(index) for index, props in rows.items() if props.get("hidden")}


def _hidden_columns(sheet: Any) -> set[int]:
    columns = sheet.dimensions.get("column_dimensions", {})
    hidden: set[int] = set()
    for key, props in columns.items():
        if not props.get("hidden"):
            continue
        match = re.fullmatch(r"([A-Z]+)(?::([A-Z]+))?", str(key).upper())
        if match:
            start = _column_number(match.group(1))
            end = _column_number(match.group(2) or match.group(1))
            hidden.update(range(start, end + 1))
    return hidden


def _inside_range(address: str, reference: str) -> bool:
    parts = reference.split(":")
    if len(parts) == 1:
        parts *= 2
    if len(parts) != 2:
        raise ValueError(f"invalid A1 range: {reference}")
    first, last = (_CELL_ADDRESS.fullmatch(item.replace("$", "")) for item in parts)
    if not first or not last:
        raise ValueError(f"invalid A1 range: {reference}")
    cell = _CELL_ADDRESS.fullmatch(address)
    assert cell is not None
    row = int(cell.group(2))
    col = _column_number(cell.group(1))
    r1, r2 = int(first.group(2)), int(last.group(2))
    c1, c2 = _column_number(first.group(1)), _column_number(last.group(1))
    return r1 <= row <= r2 and c1 <= col <= c2


def _token_counter(model: str | None, tokenizer: Callable[[str], int] | None):
    if tokenizer is not None:
        def count(text: str) -> tuple[int, str]:
            value = tokenizer(text)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("tokenizer must return a non-negative integer")
            return value, "custom"
        return count
    try:
        import tiktoken
        encoding = tiktoken.encoding_for_model(model) if model else tiktoken.get_encoding("cl100k_base")
        return lambda text: (len(encoding.encode(text)), f"tiktoken:{encoding.name}")
    except (ImportError, KeyError):
        return lambda text: (max(1, (len(text.encode("utf-8")) + 3) // 4)
                             if text else 0, "bytes_div_4_estimate")


def render_workbook_context(
    workbook: Workbook,
    *,
    sheets: Iterable[str] | None = None,
    ranges: dict[str, str] | None = None,
    visibility: str = "all",
    include_formulas: bool = True,
    include_layout: bool = True,
    max_tokens: int | None = None,
    model: str | None = None,
    tokenizer: Callable[[str], int] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Create a compact, deterministic prompt/rendering projection.

    visibility='all' is the safe default: hidden data remains available and hidden
    coordinates are described once in sheet layout metadata. visibility='visible'
    omits cells in hidden rows/columns without changing the source workbook.
    Token budgets are enforced against the serialized projection, not file size.
    """
    if visibility not in {"all", "visible"}:
        raise ValueError("visibility must be 'all' or 'visible'")
    if max_tokens is not None and max_tokens < 1:
        raise ValueError("max_tokens must be positive")
    selected_names = set(sheets) if sheets is not None else None
    selected = [sheet for sheet in workbook.sheets
                if selected_names is None or sheet.name in selected_names]
    missing = selected_names - {sheet.name for sheet in selected} if selected_names else set()
    if missing:
        raise KeyError("worksheet(s) not found: " + ", ".join(sorted(missing)))

    graph = build_formula_graph(workbook)
    context: dict[str, Any] = {
        "$aijson": "1.0",
        "kind": "workbook_context",
        "workbook": {"id": workbook.id, "title": workbook.title, "sheets": []},
    }
    context["workbook"] = {key: value for key, value in context["workbook"].items()
                           if value is not None}
    counter = _token_counter(model, tokenizer)
    omitted: list[str] = []
    considered = 0
    accepted = 0

    def measure() -> tuple[int, str]:
        encoded = json.dumps(context, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        return counter(encoded)

    for sheet in selected:
        rows_hidden = _hidden_rows(sheet)
        cols_hidden = _hidden_columns(sheet)
        sheet_view: dict[str, Any] = {
            "id": sheet.id,
            "name": sheet.name,
            "visibility": sheet.visibility,
            "cells": [],
        }
        if include_layout:
            layout: dict[str, Any] = {}
            if rows_hidden:
                layout["hidden_rows"] = sorted(rows_hidden)
            if cols_hidden:
                layout["hidden_columns"] = sorted(cols_hidden)
            if sheet.merges:
                layout["merged_ranges"] = sorted(sheet.merges)
            dims = sheet.dimensions
            if dims.get("freeze_panes"):
                layout["freeze_panes"] = dims["freeze_panes"]
            if dims.get("auto_filter", {}).get("ref"):
                layout["auto_filter"] = dims["auto_filter"]["ref"]
            row_sizes = {key: value.get("height") for key, value in
                         dims.get("row_dimensions", {}).items() if value.get("height") is not None}
            col_sizes = {key: value.get("width") for key, value in
                         dims.get("column_dimensions", {}).items() if value.get("width") is not None}
            if row_sizes:
                layout["row_heights"] = row_sizes
            if col_sizes:
                layout["column_widths"] = col_sizes
            if layout:
                sheet_view["layout"] = layout
        context["workbook"]["sheets"].append(sheet_view)

        for cell in sorted(sheet.cells, key=lambda item: _address_sort_key(item.address)):
            considered += 1
            if ranges and sheet.name in ranges and not _inside_range(cell.address, ranges[sheet.name]):
                continue
            address_match = _CELL_ADDRESS.fullmatch(cell.address)
            assert address_match is not None
            row_index = int(address_match.group(2))
            column_index = _column_number(address_match.group(1))
            if visibility == "visible" and (row_index in rows_hidden or column_index in cols_hidden):
                continue
            item: dict[str, Any] = {"a": cell.address}
            if cell.value is not None:
                item["v"] = cell.value
            if include_formulas and cell.formula is not None:
                item["f"] = cell.formula.expression
                if cell.formula.cached_value is not None:
                    item["r"] = cell.formula.cached_value
                item["d"] = graph["dependencies"].get(f"{sheet.name}!{cell.address}", [])
            if cell.style_id is not None:
                item["s"] = cell.style_id
            if cell.hyperlink is not None:
                item["h"] = cell.hyperlink
            if cell.comment is not None:
                item["c"] = cell.comment
            sheet_view["cells"].append(item)
            accepted += 1
            if max_tokens is not None:
                count, _ = measure()
                if count > max_tokens:
                    sheet_view["cells"].pop()
                    accepted -= 1
                    omitted.append(f"{sheet.name}!{cell.address}")

    count, method = measure()
    if max_tokens is not None and count > max_tokens:
        raise ValueError(
            f"fixed workbook metadata requires {count} {method} tokens, "
            f"exceeding max_tokens={max_tokens}"
        )
    report = {
        "tokens": count,
        "tokenizer": method,
        "max_tokens": max_tokens,
        "truncated": bool(omitted),
        "cells_considered": considered,
        "cells_included": accepted,
        "cells_omitted": len(omitted),
        "omitted_cells": omitted,
        "formula_cycles": graph["cycles"],
    }
    return context, report
