"""Deterministic, auditable workbook query, profiling and transformation workflows.

These operations work offline and do not require an LLM. Proposed edits are inert
patches; applying them requires an explicit approval flag and a matching base digest.
"""
from __future__ import annotations

from copy import deepcopy
from statistics import median
from typing import Any

from .formula_intelligence import analyze_formula
from .workbook import Cell, Workbook
from .workbook_changes import apply_workbook_patch, diff_workbooks, invert_workbook_patch, workbook_digest
from .workbook_ops import _parse_range, get_cell, iter_range, set_formula, set_value


def _sheet(workbook: Workbook, name: str):
    selected = next((item for item in workbook.sheets if item.name == name), None)
    if selected is None:
        raise KeyError(f"worksheet not found: {name}")
    return selected


def _value(cell):
    if cell is None:
        return None
    if cell.formula is not None:
        cached = cell.formula.cached_value
        return cached.get("value") if cached else None
    return cell.value.get("value") if cell.value else None


def _column_letters(column: int) -> str:
    letters = ""
    while column:
        column, remainder = divmod(column - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def query_range(workbook: Workbook, *, sheet: str, reference: str,
                include_formulas: bool = True,
                max_cells: int = 100_000) -> dict[str, Any]:
    """Return a bounded rectangular query result with coordinate-complete provenance."""
    if not isinstance(max_cells, int) or isinstance(max_cells, bool) or max_cells < 1:
        raise ValueError("max_cells must be a positive integer")
    start_row, start_col, end_row, end_col = _parse_range(reference)
    area = (end_row - start_row + 1) * (end_col - start_col + 1)
    if area > max_cells:
        raise ValueError("query range exceeds configured cell limit")
    selected = _sheet(workbook, sheet)
    rows = []
    provenance = []
    for row_offset, row in enumerate(iter_range(selected, reference)):
        values, row_sources = [], []
        for col_offset, cell in enumerate(row):
            values.append(cell.formula.expression if include_formulas and cell and cell.formula
                          else _value(cell))
            address = cell.address if cell is not None else (
                f"{_column_letters(start_col + col_offset)}{start_row + row_offset}")
            row_sources.append({"sheet": selected.name, "cell": address})
        rows.append(values)
        provenance.append(row_sources)
    return {"values": rows, "provenance": provenance,
            "source": {"sheet": selected.name, "range": reference},
            "workbook_digest": workbook_digest(workbook)}


def profile_range(workbook: Workbook, *, sheet: str, reference: str,
                  max_cells: int = 100_000) -> dict[str, Any]:
    """Profile a range and flag numeric outliers using the Tukey IQR rule."""
    result = query_range(workbook, sheet=sheet, reference=reference, include_formulas=False, max_cells=max_cells)
    values = [value for row in result["values"] for value in row]
    populated = [value for value in values if value is not None and value != ""]
    numbers = sorted(value for value in populated
                     if isinstance(value, (int, float)) and not isinstance(value, bool))
    counts: dict[str, int] = {}
    for value in populated:
        kind = "boolean" if isinstance(value, bool) else type(value).__name__
        counts[kind] = counts.get(kind, 0) + 1
    outliers = []
    if len(numbers) >= 4:
        midpoint = len(numbers) // 2
        lower = numbers[:midpoint]
        upper = numbers[midpoint + (len(numbers) % 2):]
        q1, q3 = median(lower), median(upper)
        spread = q3 - q1
        low, high = q1 - 1.5 * spread, q3 + 1.5 * spread
        for row_index, row in enumerate(result["values"]):
            for col_index, value in enumerate(row):
                if isinstance(value, (int, float)) and not isinstance(value, bool) and (value < low or value > high):
                    outliers.append({"row_index": row_index, "column_index": col_index, "value": value})
    return {
        "source": result["source"], "workbook_digest": result["workbook_digest"],
        "total_cells": len(values), "populated_cells": len(populated),
        "blank_cells": len(values) - len(populated),
        "distinct_values": len({repr(value) for value in populated}),
        "type_counts": counts,
        "numeric": ({"count": len(numbers), "min": min(numbers), "max": max(numbers),
                     "mean": sum(numbers) / len(numbers)} if numbers else None),
        "numeric_outliers_iqr": outliers,
    }


def preview_transform(workbook: Workbook, operations: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate and preview a small declarative edit set without mutating the source."""
    if not isinstance(operations, list) or not operations:
        raise ValueError("operations must be a non-empty list")
    candidate = Workbook.from_dict(deepcopy(workbook.to_dict()))
    if len(operations) > 100:
        raise ValueError("a workbook transform preview may contain at most 100 operations")
    allowed = {"set_value", "set_formula", "set_style", "set_hyperlink", "set_comment", "set_rich_text", "set_sheet_property", "rename_sheet"}
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") not in allowed:
            raise ValueError("unsupported workbook transformation operation")
        kind = operation["op"]
        if kind == "rename_sheet":
            if set(operation) != {"op", "sheet", "name"}:
                raise ValueError("rename_sheet requires op, sheet and name")
            _sheet(candidate, operation["sheet"]).name = operation["name"]
        elif kind == "set_value":
            if set(operation) - {"op", "sheet", "address", "value", "value_type"} or not {"op", "sheet", "address", "value"} <= set(operation):
                raise ValueError("set_value requires op, sheet, address and value")
            selected = _sheet(candidate, operation["sheet"])
            set_value(selected, operation["address"], operation["value"],
                      value_type=operation.get("value_type"))
        elif kind == "set_formula":
            if set(operation) != {"op", "sheet", "address", "expression"}:
                raise ValueError("set_formula requires op, sheet, address and expression")
            selected = _sheet(candidate, operation["sheet"])
            set_formula(selected, operation["address"], operation["expression"])
        elif kind in {"set_style", "set_hyperlink", "set_comment", "set_rich_text"}:
            if set(operation) != {"op", "sheet", "address", "value"}:
                raise ValueError(f"{kind} requires op, sheet, address and value")
            selected = _sheet(candidate, operation["sheet"])
            cell = get_cell(selected, operation["address"])
            if cell is None:
                if kind == "set_style" and operation["value"] is None:
                    continue
                cell = Cell(operation["address"], value={"type": "blank", "value": None})
                selected.cells.append(cell)
            if kind == "set_style":
                style_id = operation["value"]
                if style_id is not None and str(style_id) not in candidate.styles:
                    raise ValueError(f"unknown shared style id: {style_id}")
                cell.style_id = str(style_id) if style_id is not None else None
            elif kind == "set_hyperlink":
                value = operation["value"]
                if value is not None and (not isinstance(value, dict) or not isinstance(value.get("target"), str)):
                    raise ValueError("hyperlink value must be null or an object with a target")
                cell.hyperlink = deepcopy(value)
            elif kind == "set_comment":
                value = operation["value"]
                if value is not None and (not isinstance(value, dict) or not isinstance(value.get("text"), str)):
                    raise ValueError("comment value must be null or an object with text")
                cell.comment = deepcopy(value)
            else:
                value = operation["value"]
                if not isinstance(value, list) or any(not isinstance(run, dict) or not isinstance(run.get("text"), str) for run in value):
                    raise ValueError("rich_text value must be a list of text runs")
                cell.rich_text = deepcopy(value)
        else:
            if set(operation) != {"op", "sheet", "property", "value"}:
                raise ValueError("set_sheet_property requires op, sheet, property and value")
            selected = _sheet(candidate, operation["sheet"])
            property_name = operation["property"]
            if property_name not in {"dimensions", "merges", "tables", "validations",
                                     "conditional_formats", "drawings", "protection", "print_settings"}:
                raise ValueError(f"unsupported presentation property: {property_name}")
            setattr(selected, property_name, deepcopy(operation["value"]))
    candidate = Workbook.from_dict(candidate.to_dict())
    patch = diff_workbooks(workbook, candidate)
    changes = []
    for operation in patch["operations"]:
        if operation["op"] in {"set_cell", "delete_cell"}:
            selected = next(item for item in workbook.sheets if item.id == operation["sheet_id"])
            changes.append({"sheet": selected.name, "cell": operation["address"],
                            "operation": operation["op"]})
        elif operation["op"] == "rename_sheet":
            changes.append({"sheet": operation["from"], "operation": "rename_sheet",
                            "new_name": operation["to"]})
        elif operation["op"] == "set_sheet_property":
            selected = next(item for item in workbook.sheets if item.id == operation["sheet_id"])
            changes.append({"sheet": selected.name, "operation": "set_sheet_property",
                            "property": operation["property"]})
    return {
        "kind": "workbook_transform_preview", "base_digest": patch["base_digest"],
        "target_digest": patch["target_digest"], "patch": patch,
        "undo_patch": invert_workbook_patch(workbook, patch),
        "provenance": {"base_digest": patch["base_digest"], "target_digest": patch["target_digest"]},
        "changes": changes, "change_count": len(changes), "requires_approval": True,
    }


def approve_transform(workbook: Workbook, preview: dict[str, Any], *,
                      approved: bool = False) -> Workbook:
    """Apply a preview only after explicit approval and a fresh base-digest check."""
    if approved is not True:
        raise PermissionError("explicit approval is required to apply workbook changes")
    if not isinstance(preview, dict) or preview.get("kind") != "workbook_transform_preview":
        raise ValueError("invalid workbook transform preview")
    if workbook_digest(workbook) != preview.get("base_digest"):
        raise ValueError("workbook changed after preview; regenerate the preview")
    return apply_workbook_patch(workbook, preview["patch"])


def explain_formula(expression: str) -> dict[str, Any]:
    """Return a lexical formula explanation without evaluating the expression."""
    analysis = analyze_formula(expression)
    return {
        "expression": expression, "functions": analysis.get("functions", []),
        "named_references": analysis.get("named_references", []),
        "volatile": analysis.get("volatile", []),
        "external_references": analysis.get("external_references", []),
        "structured_references": analysis.get("structured_references", []),
        "calculation": "not_performed",
    }


def infer_schema(workbook: Workbook, *, sheet: str, reference: str,
                 header_row: int = 1, max_cells: int = 100_000) -> dict[str, Any]:
    """Infer a conservative column schema from an offline worksheet range."""
    if header_row < 1:
        raise ValueError("header_row must be positive")
    result = query_range(workbook, sheet=sheet, reference=reference,
                         include_formulas=False, max_cells=max_cells)
    values = result["values"]
    if not values or header_row > len(values):
        raise ValueError("header_row is outside the selected range")
    headers = [str(value) if value not in (None, "") else f"column_{index+1}"
               for index, value in enumerate(values[header_row-1])]
    fields = []
    for column_index, name in enumerate(headers):
        samples = [row[column_index] for row in values[header_row:]
                   if column_index < len(row) and row[column_index] not in (None, "")]
        types = set()
        for value in samples:
            if isinstance(value, bool):
                types.add("boolean")
            elif isinstance(value, (int, float)):
                types.add("number")
            elif isinstance(value, str):
                try:
                    import datetime as dt
                    if len(value) == 10:
                        dt.date.fromisoformat(value)
                        types.add("date")
                    else:
                        dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
                        types.add("datetime")
                except ValueError:
                        types.add("string")
            else:
                types.add(type(value).__name__)
        fields.append({
            "name": name, "inferred_type": next(iter(types)) if len(types) == 1 else
            "mixed" if types else "unknown",
            "observed_types": sorted(types), "non_null_count": len(samples),
            "null_count": max(0, len(values)-header_row-len(samples)),
            "distinct_count": len({repr(value) for value in samples}),
        })
    return {"source": result["source"], "workbook_digest": result["workbook_digest"],
            "header_row": header_row, "fields": fields}


def validate_range(workbook: Workbook, *, sheet: str, reference: str,
                   rules: dict[str, dict[str, Any]],
                   max_cells: int = 100_000) -> dict[str, Any]:
    """Run declarative, deterministic data-quality rules over a header-based range."""
    result = query_range(workbook, sheet=sheet, reference=reference,
                         include_formulas=False, max_cells=max_cells)
    rows = result["values"]
    if not rows:
        raise ValueError("selected range is empty")
    headers = [str(value) if value not in (None, "") else f"column_{index+1}"
               for index, value in enumerate(rows[0])]
    if not isinstance(rules, dict):
        raise TypeError("rules must be an object keyed by column name")
    unknown = set(rules) - set(headers)
    if unknown:
        raise ValueError("rules refer to unknown columns: " + ", ".join(sorted(unknown)))
    allowed = {"required", "type", "min", "max", "max_length", "allowed_values"}
    type_names = {"string", "number", "boolean", "date", "datetime"}
    # Validate the complete rule set before scanning rows, including header-only ranges.
    for name, rule in rules.items():
        if not isinstance(rule, dict) or set(rule) - allowed:
            raise ValueError(f"unsupported validation rule for column {name}")
        if "required" in rule and not isinstance(rule["required"], bool):
            raise TypeError(f"required must be boolean for column {name}")
        if "type" in rule and rule["type"] not in type_names:
            raise ValueError(f"unsupported validation type: {rule['type']}")
        if any(key in rule and (not isinstance(rule[key], (int, float)) or isinstance(rule[key], bool))
               for key in ("min", "max")):
            raise TypeError(f"min/max must be numeric for column {name}")
        if "min" in rule and "max" in rule and rule["min"] > rule["max"]:
            raise ValueError(f"min cannot exceed max for column {name}")
        if "max_length" in rule and (not isinstance(rule["max_length"], int)
                                     or isinstance(rule["max_length"], bool)
                                     or rule["max_length"] < 0):
            raise ValueError(f"max_length must be a non-negative integer for column {name}")
        if "allowed_values" in rule and not isinstance(rule["allowed_values"], list):
            raise TypeError(f"allowed_values must be a list for column {name}")
    issues = []
    for row_index, row in enumerate(rows[1:], 2):
        for column_index, name in enumerate(headers):
            if name not in rules:
                continue
            rule = rules[name]
            value = row[column_index] if column_index < len(row) else None
            source_cell = result["provenance"][row_index-1][column_index]
            location = {"sheet": sheet, "cell": source_cell["cell"] if source_cell else None,
                        "column": name, "row_index": row_index}
            if rule.get("required") and value in (None, ""):
                issues.append({**location, "code": "REQUIRED", "message": "value is required"})
                continue
            if value in (None, ""):
                continue
            expected = rule.get("type")
            if expected:
                valid = {
                    "string": isinstance(value, str),
                    "number": isinstance(value, (int, float)) and not isinstance(value, bool),
                    "boolean": isinstance(value, bool),
                    "date": isinstance(value, str) and len(value) == 10 and value[4:5] == "-",
                    "datetime": isinstance(value, str) and "T" in value,
                }[expected]
                if not valid:
                    issues.append({**location, "code": "TYPE", "message": f"expected {expected}"})
                    continue
            if "min" in rule and isinstance(value, (int, float)) and value < rule["min"]:
                issues.append({**location, "code": "MIN", "message": f"value is below {rule['min']}"})
            if "max" in rule and isinstance(value, (int, float)) and value > rule["max"]:
                issues.append({**location, "code": "MAX", "message": f"value exceeds {rule['max']}"})
            if "max_length" in rule and isinstance(value, str) and len(value) > rule["max_length"]:
                issues.append({**location, "code": "MAX_LENGTH", "message": "text is too long"})
            if "allowed_values" in rule and value not in rule["allowed_values"]:
                issues.append({**location, "code": "ALLOWED_VALUES", "message": "value is not in the allowed set"})
    return {"source": result["source"], "workbook_digest": result["workbook_digest"],
            "checked_rows": max(0, len(rows)-1), "issue_count": len(issues),
            "valid": not issues, "issues": issues}
