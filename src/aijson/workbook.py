from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

WORKBOOK_MODEL_VERSION = "1.0"
_CELL_ADDRESS = re.compile(r"^\$?([A-Z]{1,3})\$?([1-9][0-9]*)$", re.IGNORECASE)


def _validate_address(address: str) -> str:
    if not isinstance(address, str) or not _CELL_ADDRESS.fullmatch(address):
        raise ValueError(f"invalid A1 cell address: {address!r}")
    match = _CELL_ADDRESS.fullmatch(address)
    assert match is not None
    column = 0
    for char in match.group(1).upper():
        column = column * 26 + ord(char) - 64
    if column > 16384 or int(match.group(2)) > 1048576:
        raise ValueError(f"cell address exceeds Excel worksheet limits: {address}")
    return f"{match.group(1).upper()}{int(match.group(2))}"


@dataclass(slots=True)
class Formula:
    expression: str
    dialect: str = "excel-a1"
    cached_value: dict[str, Any] | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    extensions: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.expression, str) or not self.expression:
            raise ValueError("formula.expression must be a non-empty string")
        if not isinstance(self.dialect, str) or not self.dialect:
            raise ValueError("formula.dialect must be a non-empty string")
        if self.cached_value is not None and not isinstance(self.cached_value, dict):
            raise TypeError("formula.cached_value must be a typed value object")
        if not isinstance(self.attributes, dict) or not isinstance(self.extensions, dict):
            raise TypeError("formula attributes and extensions must be objects")

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"expression": self.expression, "dialect": self.dialect}
        if self.cached_value is not None:
            result["cached_value"] = self.cached_value
        if self.attributes:
            result["attributes"] = self.attributes
        if self.extensions:
            result["extensions"] = self.extensions
        return result

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Formula":
        data = dict(value)
        known = {"expression", "dialect", "cached_value", "attributes", "extensions"}
        unknown = {key: data.pop(key) for key in list(data) if key not in known}
        if unknown:
            data.setdefault("extensions", {}).setdefault("org.aijson.unknown_fields", {}).update(unknown)
        return cls(**data)


@dataclass(slots=True)
class Cell:
    address: str
    value: dict[str, Any] | None = None
    formula: Formula | None = None
    style_id: str | None = None
    hyperlink: dict[str, Any] | None = None
    comment: dict[str, Any] | None = None
    extensions: dict[str, Any] = field(default_factory=dict)
    rich_text: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.address = _validate_address(self.address)
        if self.value is not None:
            if not isinstance(self.value, dict) or not isinstance(self.value.get("type"), str):
                raise TypeError("cell.value must be a typed value object with a type")
            if "value" not in self.value and self.value["type"] not in {"blank", "error"}:
                raise ValueError("cell.value requires a value field for this type")
        if self.formula is not None and not isinstance(self.formula, Formula):
            if isinstance(self.formula, dict):
                self.formula = Formula.from_dict(self.formula)
            else:
                raise TypeError("cell.formula must be a Formula")
        if self.value is None and self.formula is None and not self.extensions and not self.rich_text and self.style_id is None and self.hyperlink is None and self.comment is None:
            raise ValueError("empty cells must be omitted from sparse worksheets")
        if not isinstance(self.extensions, dict) or not isinstance(self.rich_text, list):
            raise TypeError("cell extensions must be an object and rich_text must be a list")

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"address": self.address}
        if self.value is not None:
            result["value"] = self.value
        if self.formula is not None:
            result["formula"] = self.formula.to_dict()
        for key in ("style_id", "hyperlink", "comment"):
            value = getattr(self, key)
            if value is not None:
                result[key] = value
        if self.extensions:
            result["extensions"] = self.extensions
        if self.rich_text:
            result["rich_text"] = self.rich_text
        return result

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Cell":
        data = dict(value)
        known = {"address", "value", "formula", "style_id", "hyperlink", "comment", "extensions", "rich_text"}
        unknown = {key: data.pop(key) for key in list(data) if key not in known}
        if unknown:
            data.setdefault("extensions", {}).setdefault("org.aijson.unknown_fields", {}).update(unknown)
        if isinstance(data.get("formula"), dict):
            data["formula"] = Formula.from_dict(data["formula"])
        return cls(**data)


@dataclass(slots=True)
class Sheet:
    id: str
    name: str
    cells: list[Cell] = field(default_factory=list)
    kind: str = "grid"
    visibility: str = "visible"
    merges: list[str] = field(default_factory=list)
    dimensions: dict[str, Any] = field(default_factory=dict)
    tables: list[dict[str, Any]] = field(default_factory=list)
    validations: list[dict[str, Any]] = field(default_factory=list)
    conditional_formats: list[dict[str, Any]] = field(default_factory=list)
    drawings: list[dict[str, Any]] = field(default_factory=list)
    extensions: dict[str, Any] = field(default_factory=dict)
    protection: dict[str, Any] = field(default_factory=dict)
    print_settings: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id or not isinstance(self.id, str):
            raise ValueError("sheet.id must be a non-empty string")
        if not self.name or len(self.name) > 31 or any(c in self.name for c in "[]:*?/\\"):
            raise ValueError(f"invalid Excel worksheet name: {self.name!r}")
        if self.kind not in {"grid", "chart", "dialog", "macro"}:
            raise ValueError(f"unsupported sheet kind: {self.kind}")
        if self.visibility not in {"visible", "hidden", "very_hidden"}:
            raise ValueError(f"invalid sheet visibility: {self.visibility}")
        if not all(isinstance(cell, Cell) for cell in self.cells):
            raise TypeError("sheet.cells must contain Cell objects")
        addresses = [cell.address for cell in self.cells]
        if len(addresses) != len(set(addresses)):
            raise ValueError(f"duplicate cell address in sheet {self.name}")
        if not all(isinstance(item, str) for item in self.merges):
            raise TypeError("sheet.merges must contain range strings")
        for key in ("dimensions", "extensions", "protection", "print_settings"):
            if not isinstance(getattr(self, key), dict):
                raise TypeError(f"sheet.{key} must be an object")
        for key in ("tables", "validations", "conditional_formats", "drawings"):
            if not isinstance(getattr(self, key), list) or not all(
                isinstance(item, dict) for item in getattr(self, key)
            ):
                raise TypeError(f"sheet.{key} must be a list of objects")

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": self.id, "name": self.name, "kind": self.kind,
            "visibility": self.visibility,
            "cells": [cell.to_dict() for cell in sorted(
                self.cells, key=lambda item: _address_sort_key(item.address)
            )],
        }
        for key in ("merges", "dimensions", "tables", "validations",
                    "conditional_formats", "drawings", "extensions", "protection", "print_settings"):
            value = getattr(self, key)
            if value:
                result[key] = value
        return result

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Sheet":
        data = dict(value)
        known = {"id", "name", "cells", "kind", "visibility", "merges", "dimensions",
                 "tables", "validations", "conditional_formats", "drawings", "extensions", "protection", "print_settings"}
        unknown = {key: data.pop(key) for key in list(data) if key not in known}
        if unknown:
            data.setdefault("extensions", {}).setdefault("org.aijson.unknown_fields", {}).update(unknown)
        data["cells"] = [Cell.from_dict(cell) for cell in data.get("cells", [])]
        return cls(**data)


def _address_sort_key(address: str) -> tuple[int, int]:
    match = _CELL_ADDRESS.fullmatch(address)
    assert match is not None
    column = 0
    for char in match.group(1).upper():
        column = column * 26 + ord(char) - 64
    return int(match.group(2)), column


@dataclass(slots=True)
class Workbook:
    sheets: list[Sheet] = field(default_factory=list)
    id: str | None = None
    title: str | None = None
    date_system: str = "1900"
    locale: str | None = None
    calculation: dict[str, Any] = field(default_factory=dict)
    styles: dict[str, Any] = field(default_factory=dict)
    style_components: dict[str, Any] = field(default_factory=dict)
    defined_names: list[dict[str, Any]] = field(default_factory=list)
    properties: dict[str, Any] = field(default_factory=dict)
    extensions: dict[str, Any] = field(default_factory=dict)
    version: str = WORKBOOK_MODEL_VERSION

    def __post_init__(self) -> None:
        if self.version != WORKBOOK_MODEL_VERSION:
            raise ValueError(f"unsupported workbook model version: {self.version}")
        if self.date_system not in {"1900", "1904"}:
            raise ValueError("date_system must be '1900' or '1904'")
        if not all(isinstance(sheet, Sheet) for sheet in self.sheets):
            raise TypeError("workbook.sheets must contain Sheet objects")
        ids = [sheet.id for sheet in self.sheets]
        names = [sheet.name.casefold() for sheet in self.sheets]
        if len(ids) != len(set(ids)):
            raise ValueError("worksheet IDs must be unique")
        if len(names) != len(set(names)):
            raise ValueError("worksheet names must be unique, case-insensitively")
        for key in ("calculation", "styles", "style_components", "properties", "extensions"):
            if not isinstance(getattr(self, key), dict):
                raise TypeError(f"workbook.{key} must be an object")

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "$aijson": WORKBOOK_MODEL_VERSION,
            "kind": "workbook",
            "workbook": {
                "version": self.version,
                "date_system": self.date_system,
                "sheets": [sheet.to_dict() for sheet in self.sheets],
            },
        }
        data = result["workbook"]
        for key in ("id", "title", "locale", "calculation", "styles", "style_components",
                    "defined_names", "properties", "extensions"):
            value = getattr(self, key)
            if value is not None and value != {} and value != []:
                data[key] = value
        return result

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Workbook":
        if value.get("$aijson") != "1.0":
            raise ValueError("unsupported or missing AIJSON envelope version")
        if value.get("kind") != "workbook" or not isinstance(value.get("workbook"), dict):
            raise ValueError("AIJSON workbook payload must have kind='workbook' and a workbook object")
        data = dict(value["workbook"])
        known = {"sheets", "id", "title", "date_system", "locale", "calculation",
                 "styles", "style_components", "defined_names", "properties", "extensions", "version"}
        unknown = {key: data.pop(key) for key in list(data) if key not in known}
        if unknown:
            data.setdefault("extensions", {}).setdefault("org.aijson.unknown_fields", {}).update(unknown)
        data["sheets"] = [Sheet.from_dict(sheet) for sheet in data.get("sheets", [])]
        workbook = cls(**data)
        unknown_root = {key: item for key, item in value.items()
                        if key not in {"$aijson", "kind", "workbook"}}
        if unknown_root:
            workbook.extensions.setdefault("org.aijson.unknown_root", {}).update(unknown_root)
        return workbook


@dataclass(slots=True)
class ConversionIssue:
    code: str
    message: str
    path: str | None = None
    severity: str = "warning"
    source_feature: str | None = None

    def __post_init__(self) -> None:
        if self.severity not in {"info", "warning", "error"}:
            raise ValueError("conversion issue severity must be info, warning or error")


@dataclass(slots=True)
class ConversionReport:
    source_format: str
    target_format: str
    preserved: list[str] = field(default_factory=list)
    transformed: list[str] = field(default_factory=list)
    unsupported: list[ConversionIssue] = field(default_factory=list)
    dropped: list[ConversionIssue] = field(default_factory=list)
    warnings: list[ConversionIssue] = field(default_factory=list)

    @property
    def lossless(self) -> bool:
        return not self.dropped and not self.unsupported

    def to_dict(self) -> dict[str, Any]:
        def encode(items: list[ConversionIssue]) -> list[dict[str, Any]]:
            return [{"code": x.code, "message": x.message, "path": x.path,
                     "severity": x.severity, "source_feature": x.source_feature}
                    for x in items]
        return {
            "source_format": self.source_format, "target_format": self.target_format,
            "preserved": self.preserved, "transformed": self.transformed,
            "unsupported": encode(self.unsupported), "dropped": encode(self.dropped),
            "warnings": encode(self.warnings), "lossless": self.lossless,
        }
