"""Loss-aware XLSX workbook import/export.

The adapter uses openpyxl as an optional dependency. It never evaluates formulas,
opens external links, or executes macros. Unsupported package parts are reported.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .workbook import Cell, ConversionIssue, ConversionReport, Formula, Sheet, Workbook

XLSX_NAMESPACE = "org.aijson.xlsx"
MAX_COMPRESSED_BYTES = 64 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
MAX_ZIP_ENTRIES = 10_000


def _load_openpyxl():
    try:
        import openpyxl
        from openpyxl.styles.cell_style import StyleArray
        return openpyxl, StyleArray
    except ImportError as exc:
        raise ImportError("XLSX workbook support requires: pip install aijson[xlsx]") from exc


def _check_package(path: str | Path) -> None:
    file_path = Path(path)
    if file_path.stat().st_size > MAX_COMPRESSED_BYTES:
        raise ValueError("XLSX package exceeds the configured compressed-size limit")
    with zipfile.ZipFile(file_path) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ZIP_ENTRIES:
            raise ValueError("XLSX package contains too many ZIP entries")
        total = sum(item.file_size for item in entries)
        if total > MAX_UNCOMPRESSED_BYTES:
            raise ValueError("XLSX package exceeds the configured uncompressed-size limit")
        for item in entries:
            name = item.filename.replace("\\", "/")
            if name.startswith("/") or any(part == ".." for part in name.split("/")):
                raise ValueError("XLSX package contains an unsafe ZIP path")
            if item.file_size and item.compress_size == 0:
                raise ValueError("XLSX package contains a suspicious compressed entry")
            if item.compress_size and item.file_size / item.compress_size > 1000:
                raise ValueError("XLSX package contains a suspicious compression ratio")


def _opaque_package_parts(path: str | Path) -> list[str]:
    """List OOXML parts that the editable model does not reconstruct."""
    unsupported = []
    markers = (
        "xl/pivot", "xl/externalLinks/", "xl/connections.xml", "xl/queryTables/",
        "xl/slicers/", "xl/slicerCaches/", "xl/activeX/", "xl/embeddings/",
        "xl/vbaProject.bin", "customXml/", "xl/model/", "xl/threadedComments/",
        "xl/persons/", "xl/ctrlProps/", "customUI/",
    )
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        unsupported.extend(name for name in names if name.startswith(markers))
        for name in names:
            if name.startswith("xl/drawings/") and name.endswith(".vml"):
                unsupported.append(name)
            if name.startswith("xl/drawings/drawing") and name.endswith(".xml"):
                try:
                    root = ET.fromstring(archive.read(name))
                    # Chart graphicFrames are represented; shape/connector/group shapes are not.
                    non_chart_shapes = any(
                            node.tag.rsplit("}", 1)[-1] in {"sp", "cxnSp", "grpSp"}
                        for node in root.iter()
                    )
                    if non_chart_shapes:
                        unsupported.append(name)
                except ET.ParseError:
                    unsupported.append(name)
            if name.startswith("xl/charts/chart") and name.endswith(".xml"):
                try:
                    root = ET.fromstring(archive.read(name))
                    if any(node.tag.rsplit("}", 1)[-1] == "extLst" for node in root.iter()):
                        unsupported.append(name)
                except ET.ParseError:
                    unsupported.append(name)
            if name in {"xl/styles.xml", "xl/workbook.xml"}:
                try:
                    root = ET.fromstring(archive.read(name))
                    if any(node.tag.rsplit("}", 1)[-1] == "extLst" for node in root.iter()):
                        unsupported.append(name)
                except ET.ParseError:
                    unsupported.append(name)
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"):
                try:
                    root = ET.fromstring(archive.read(name))
                    risky = {"extLst", "legacyDrawing", "legacyDrawingHF", "controls",
                             "oleObjects", "picture", "webPublishItems"}
                    if any(node.tag.rsplit("}", 1)[-1] in risky for node in root.iter()):
                        unsupported.append(name)
                except ET.ParseError:
                    unsupported.append(name)
    return sorted(set(unsupported))


def _typed(value: Any) -> dict[str, Any] | None:
    import datetime as dt
    if value is None:
        return None
    if isinstance(value, bool):
        return {"type": "boolean", "value": value}
    if isinstance(value, dt.datetime):
        return {"type": "datetime", "value": value.isoformat()}
    if isinstance(value, dt.date):
        return {"type": "date", "value": value.isoformat()}
    if isinstance(value, dt.time):
        return {"type": "time", "value": value.isoformat()}
    if isinstance(value, dt.timedelta):
        return {"type": "duration", "value": value.total_seconds()}
    if isinstance(value, (int, float)):
        return {"type": "number", "value": value}
    if isinstance(value, str):
        return {"type": "string", "value": value}
    return {"type": "string", "value": str(value)}


def _python_value(value: dict[str, Any] | None) -> Any:
    import datetime as dt
    if value is None:
        return None
    kind, raw = value.get("type"), value.get("value")
    if kind == "date":
        return dt.date.fromisoformat(raw)
    if kind == "datetime":
        return dt.datetime.fromisoformat(raw)
    if kind == "time":
        return dt.time.fromisoformat(raw)
    if kind == "duration":
        return dt.timedelta(seconds=float(raw))
    if kind in {"string", "number", "boolean", "error"}:
        return raw
    if kind == "blank":
        return None
    raise ValueError(f"unsupported AIJSON cell value type: {kind!r}")


def _xml_text(node: Any) -> str:
    tree = node.to_tree()
    try:
        return ET.tostring(tree, encoding="unicode")
    except TypeError:
        from openpyxl.xml.functions import tostring
        return tostring(tree, encoding="unicode")


def _serialisable_values(obj: Any) -> dict[str, Any]:
    values = {}
    for key in tuple(getattr(obj, "__elements__", ())) + tuple(getattr(obj, "__attrs__", ())):
        value = getattr(obj, key, None)
        if value is None or isinstance(value, (str, int, float, bool)):
            values[key] = value
        elif isinstance(value, (list, tuple)):
            values[key] = list(value)
    return values


def _anchor_text(drawing: Any) -> str | None:
    anchor = getattr(drawing, "anchor", None)
    return _xml_text(anchor) if hasattr(anchor, "to_tree") else None


def _validation_dict(validation: Any) -> dict[str, Any]:
    keys = ("type", "operator", "formula1", "formula2", "allow_blank",
            "showDropDown", "showInputMessage", "showErrorMessage",
            "errorTitle", "error", "promptTitle", "prompt", "sqref")
    return {key: getattr(validation, key, None) for key in keys}


def from_xlsx(source: str | Path, *, preserve_package: bool = True,
              keep_vba: bool = False, max_cells: int = 5_000_000,
              max_styles: int = 100_000, max_validations: int = 100_000,
              max_conditional_rules: int = 100_000, max_drawings: int = 10_000) -> tuple[Workbook, ConversionReport]:
    """Read all worksheets and common workbook features from an XLSX/XLSM file."""
    openpyxl, _ = _load_openpyxl()
    _check_package(source)
    raw = Path(source).read_bytes() if preserve_package else None
    if keep_vba and str(source).lower().endswith(".xlsm"):
        load_kwargs = {"keep_vba": True}
    else:
        load_kwargs = {}
    book = openpyxl.load_workbook(source, data_only=False, read_only=False,
                                  keep_links=False, rich_text=True, **load_kwargs)
    report = ConversionReport("xlsx", "aijson-workbook")
    try:
        if max_styles < 1 or len(book._cell_styles) > max_styles:
            raise ValueError("XLSX style table exceeds configured limit")
        validation_count = sum(len(ws.data_validations.dataValidation) for ws in book.worksheets)
        conditional_count = sum(
            sum(len(rules) for rules in ws.conditional_formatting._cf_rules.values())
            for ws in book.worksheets
        )
        drawing_count = sum(len(ws._charts) + len(ws._images) for ws in book.worksheets)
        if validation_count > max_validations:
            raise ValueError("XLSX data validation count exceeds configured limit")
        if conditional_count > max_conditional_rules:
            raise ValueError("XLSX conditional formatting count exceeds configured limit")
        if drawing_count > max_drawings:
            raise ValueError("XLSX drawing count exceeds configured limit")
        styles = {str(index): list(style) for index, style in enumerate(book._cell_styles)}
        sheets: list[Sheet] = []
        for index, ws in enumerate(book.worksheets):
            if ws.max_row * ws.max_column > max_cells:
                raise ValueError(
                    f"worksheet {ws.title!r} exceeds the configured {max_cells:,}-cell limit"
                )
            cells: list[Cell] = []
            for row in ws.iter_rows():
                for item in row:
                    if item.value is None and not item.has_style and not item.hyperlink and not item.comment:
                        continue
                    formula = None
                    rich_text = []
                    raw_value = item.value
                    if raw_value is not None and raw_value.__class__.__name__ == "CellRichText":
                        for run in raw_value:
                            if isinstance(run, str):
                                rich_text.append({"text": run})
                            else:
                                font = getattr(run, "font", None)
                                rich_text.append({"text": str(run.text),
                                                  "font_xml": _xml_text(font) if font else None})
                        raw_value = str(raw_value)
                    value = _typed(raw_value)
                    if item.data_type == "e":
                        value = {"type": "error", "value": str(item.value)}
                    if isinstance(item.value, str) and item.value.startswith("="):
                        formula = Formula(item.value, cached_value=None)
                        value = None
                    cells.append(Cell(
                        address=item.coordinate,
                        value=value,
                        formula=formula,
                        style_id=str(item.style_id) if item.has_style else None,
                        hyperlink={"target": item.hyperlink.target, "tooltip": item.hyperlink.tooltip}
                        if item.hyperlink else None,
                        comment={"text": item.comment.text, "author": item.comment.author}
                        if item.comment else None,
                        rich_text=rich_text,
                    ))
            sheet = Sheet(
                id=f"sheet-{index + 1}",
                name=ws.title,
                cells=cells,
                visibility={"visible": "visible", "hidden": "hidden",
                            "veryHidden": "very_hidden"}.get(ws.sheet_state, "visible"),
                merges=[str(item) for item in ws.merged_cells.ranges],
                dimensions={
                    "max_row": ws.max_row, "max_column": ws.max_column,
                    "freeze_panes": ws.freeze_panes,
                    "auto_filter": {"ref": ws.auto_filter.ref} if ws.auto_filter.ref else {},
                    "row_dimensions": {
                        str(key): {"height": dim.height, "hidden": dim.hidden,
                                   "outline_level": dim.outlineLevel, "style_id": dim.style_id}
                        for key, dim in ws.row_dimensions.items()
                        if dim.height is not None or dim.hidden or dim.outlineLevel or dim.has_style
                    },
                    "column_dimensions": {
                        str(key): {"width": dim.width, "hidden": dim.hidden,
                                   "outline_level": dim.outlineLevel, "style_id": dim.style_id}
                        for key, dim in ws.column_dimensions.items()
                        if dim.width is not None or dim.hidden or dim.outlineLevel or dim.has_style
                    },
                },
                tables=[{"name": table.name, "display_name": table.displayName,
                         "ref": table.ref, "style": table.tableStyleInfo.name
                         if table.tableStyleInfo else None,
                         "header_row_count": table.headerRowCount or 1,
                         "totals_row_count": table.totalsRowCount or (1 if table.totalsRowShown else 0),
                         "columns": [{"id": column.id, "name": column.name,
                                      "totals_row_function": column.totalsRowFunction,
                                      "totals_row_label": column.totalsRowLabel}
                                     for column in table.tableColumns],
                         "table_xml": _xml_text(table)}
                        for table in ws.tables.values()],
                validations=[_validation_dict(item) for item in ws.data_validations.dataValidation],
                conditional_formats=[
                    {"sqref": str(cf.sqref), "rule_xml": _xml_text(rule)}
                    for cf, rules in ws.conditional_formatting._cf_rules.items()
                    for rule in rules
                ],
                protection=_serialisable_values(ws.protection),
                print_settings={
                    "page_setup": _serialisable_values(ws.page_setup),
                    "page_margins": _serialisable_values(ws.page_margins),
                    "print_options": _serialisable_values(ws.print_options),
                    "sheet_format": _serialisable_values(ws.sheet_format),
                    "sheet_properties": _xml_text(ws.sheet_properties),
                    "sheet_view": _xml_text(ws.sheet_view),
                    "print_area": str(ws.print_area) if ws.print_area else None,
                    "print_title_rows": ws.print_title_rows,
                    "print_title_cols": ws.print_title_cols,
                },
                drawings=[
                    {"kind": "chart", "chart_xml": ET.tostring(chart._write().to_tree(), encoding="unicode"),
                     "anchor_xml": _anchor_text(chart)}
                    for chart in ws._charts
                ] + [
                    {"kind": "image", "data_b64": base64.b64encode(image._data()).decode("ascii"),
                     "format": image.format, "width": image.width, "height": image.height,
                     "anchor_xml": _anchor_text(image)}
                    for image in ws._images
                ],
                extensions={"org.openpyxl": {"sheet_state": ws.sheet_state,
                    "auto_filter_xml": _xml_text(ws.auto_filter) if ws.auto_filter.ref else None}},
            )
            sheets.append(sheet)
        workbook = Workbook(
            sheets=sheets,
            id=Path(source).stem, title=book.properties.title,
            date_system="1904" if book.epoch.year == 1904 else "1900",
            locale=None,
            calculation={"mode": getattr(book.calculation, "calcMode", None),
                         "full_calc_on_load": getattr(book.calculation, "fullCalcOnLoad", None),
                         "force_full_calc": getattr(book.calculation, "forceFullCalc", None)},
            styles=styles,
            style_components={
                "fonts": [_xml_text(item) for item in book._fonts],
                "fills": [_xml_text(item) for item in book._fills],
                "borders": [_xml_text(item) for item in book._borders],
                "alignments": [_xml_text(item) for item in book._alignments],
                "protections": [_xml_text(item) for item in book._protections],
                "number_formats": list(book._number_formats),
                "differential_styles": [
                    _xml_text(item) for item in book._differential_styles.styles
                ],
            },
            defined_names=[{"name": item.name, "attr_text": item.attr_text,
                             "local_sheet_id": item.localSheetId}
                            for item in book.defined_names.values()] + [
                {"name": item.name, "attr_text": item.attr_text, "local_sheet_id": index}
                for index, ws in enumerate(book.worksheets)
                for item in ws.defined_names.values()
            ],
            properties={"workbook_protection": _serialisable_values(book.security), "creator": book.properties.creator, "title": book.properties.title,
                        "subject": book.properties.subject, "description": book.properties.description,
                        "keywords": book.properties.keywords, "category": book.properties.category},
            extensions={},
        )
        if raw is not None:
            snapshot = json.dumps(workbook.to_dict(), sort_keys=True, separators=(",", ":"))
            import base64
            workbook.extensions[XLSX_NAMESPACE] = {
                "source_package_b64": base64.b64encode(raw).decode("ascii"),
                "snapshot_sha256": hashlib.sha256(snapshot.encode("utf-8")).hexdigest(),
                "source_suffix": Path(source).suffix.lower(),
                "opaque_parts": _opaque_package_parts(source),
            }
            report.preserved.append("original OOXML package (opaque, inert)")
        report.preserved.extend(["worksheets", "cell values", "formula expressions",
                                 "merged ranges", "visibility", "row/column dimensions",
                                 "freeze panes", "data validations", "defined names", "shared styles",
                                 "conditional formatting", "rich text", "sheet protection",
                                 "print/page settings", "charts and images as editable drawing definitions"])
        report.warnings.append(ConversionIssue(
            "FORMULA_CACHE_UNAVAILABLE",
            "openpyxl exposes formula source but not cached formula results; cached values are not reconstructed.",
            severity="warning", source_feature="formula cached result"))
        if any(ws._charts or ws._images for ws in book.worksheets):
            report.preserved.append("charts and images as editable drawing definitions")
        if keep_vba:
            report.warnings.append(ConversionIssue(
                "VBA_PRESERVATION_REQUIRES_OPAQUE_PACKAGE",
                "VBA payload is retained in the original package only when the source is XLSM; editing/export requires explicit macro-preservation handling.",
                source_feature="VBA"))
        return workbook, report
    finally:
        book.close()


def to_xlsx(workbook: Workbook, target: str | Path, *,
            strict: bool = False, preserve_opaque_package: bool = True) -> ConversionReport:
    """Write a workbook. Unchanged imported workbooks can be emitted byte-for-byte."""
    openpyxl, StyleArray = _load_openpyxl()
    report = ConversionReport("aijson-workbook", "xlsx")
    opaque = workbook.extensions.get(XLSX_NAMESPACE, {})
    if preserve_opaque_package and isinstance(opaque, dict) and opaque.get("source_package_b64"):
        snapshot_payload = workbook.to_dict()
        snapshot_payload["workbook"].pop("extensions", None)
        # The original snapshot was taken before adding this adapter's own extension.
        snapshot = json.dumps(snapshot_payload, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(snapshot.encode("utf-8")).hexdigest()
        if digest == opaque.get("snapshot_sha256"):
            import base64
            Path(target).write_bytes(base64.b64decode(opaque["source_package_b64"]))
            report.preserved.append("original OOXML package (byte-for-byte)")
            return report
    if strict and opaque.get("source_package_b64"):
        raise ValueError("strict export refuses to rebuild an edited workbook with opaque source parts")
    book = openpyxl.Workbook()
    if workbook.sheets:
        book.remove(book.active)
    book.epoch = openpyxl.utils.datetime.CALENDAR_MAC_1904 if workbook.date_system == "1904" else openpyxl.utils.datetime.CALENDAR_WINDOWS_1900
    for key, value in workbook.calculation.items():
        mapped = {"mode": "calcMode", "full_calc_on_load": "fullCalcOnLoad",
                  "force_full_calc": "forceFullCalc"}.get(key, key)
        if hasattr(book.calculation, mapped) and value is not None:
            setattr(book.calculation, mapped, value)
    for key, value in workbook.properties.items():
        if hasattr(book.properties, key) and value is not None:
            setattr(book.properties, key, value)
    components = workbook.style_components
    if components:
        from openpyxl.utils.indexed_list import IndexedList
        from openpyxl.styles import Font, PatternFill, Border, Alignment, Protection
        component_types = {
            "fonts": Font, "fills": PatternFill, "borders": Border,
            "alignments": Alignment, "protections": Protection,
        }
        for key, component_type in component_types.items():
            if components.get(key):
                try:
                    setattr(book, "_" + key, IndexedList([
                        component_type.from_tree(ET.fromstring(item))
                        for item in components[key]
                    ]))
                except (TypeError, ValueError, ET.ParseError) as exc:
                    report.warnings.append(ConversionIssue("STYLE_COMPONENT_NOT_RESTORED",
                        f"Could not restore {key}: {exc}", source_feature=key))
        if components.get("number_formats"):
            book._number_formats = IndexedList(components["number_formats"])
        if components.get("differential_styles"):
            from openpyxl.styles.differential import DifferentialStyle
            try:
                book._differential_styles.styles = [
                    DifferentialStyle.from_tree(ET.fromstring(item))
                    for item in components["differential_styles"]
                ]
            except (TypeError, ValueError, ET.ParseError) as exc:
                report.warnings.append(ConversionIssue("DIFFERENTIAL_STYLES_NOT_RESTORED",
                    str(exc), source_feature="conditional formatting styles"))
    for style_key, style_values in workbook.styles.items():
        try:
            while len(book._cell_styles) <= int(style_key):
                book._cell_styles.append(StyleArray())
            book._cell_styles[int(style_key)] = StyleArray(*style_values)
        except (TypeError, ValueError):
            report.warnings.append(ConversionIssue("STYLE_NOT_RESTORED",
                f"Could not restore style {style_key}", source_feature="style"))
    for defined_name in workbook.defined_names:
        if defined_name.get("local_sheet_id") is None:
            try:
                from openpyxl.workbook.defined_name import DefinedName
                book.defined_names.add(DefinedName(
                    name=defined_name["name"], attr_text=defined_name["attr_text"]))
            except (KeyError, TypeError, ValueError) as exc:
                report.unsupported.append(ConversionIssue("DEFINED_NAME_NOT_RESTORED",
                    str(exc), source_feature="defined name"))
    for sheet_index, sheet in enumerate(workbook.sheets):
        ws = book.create_sheet(sheet.name)
        ws.sheet_state = {"visible": "visible", "hidden": "hidden",
                          "very_hidden": "veryHidden"}[sheet.visibility]
        for cell in sheet.cells:
            target_cell = ws[cell.address]
            if cell.rich_text and cell.value and cell.value.get("type") == "string":
                try:
                    from openpyxl.cell.rich_text import CellRichText, TextBlock
                    from openpyxl.cell.text import InlineFont
                    runs = []
                    for run in cell.rich_text:
                        font_xml = run.get("font_xml")
                        font = InlineFont.from_tree(ET.fromstring(font_xml)) if font_xml else InlineFont()
                        runs.append(TextBlock(font, run.get("text", "")))
                    target_cell.value = CellRichText(*runs)
                except (ImportError, TypeError, ValueError, ET.ParseError) as exc:
                    report.unsupported.append(ConversionIssue("RICH_TEXT_NOT_RESTORED",
                        str(exc), path=f"{sheet.name}!{cell.address}", source_feature="rich text"))
                    target_cell.value = _python_value(cell.value)
            elif cell.formula is not None:
                target_cell.value = cell.formula.expression
            else:
                target_cell.value = _python_value(cell.value)
                if cell.value and cell.value.get("type") == "error":
                    target_cell.data_type = "e"
            if cell.style_id is not None:
                try:
                    target_cell._style = book._cell_styles[int(cell.style_id)]
                except (IndexError, ValueError):
                    report.warnings.append(ConversionIssue("UNKNOWN_STYLE_ID",
                        f"Style {cell.style_id} not found", path=f"{sheet.name}!{cell.address}"))
            if cell.hyperlink:
                target_cell.hyperlink = cell.hyperlink.get("target")
                target_cell.tooltip = cell.hyperlink.get("tooltip")
            if cell.comment:
                from openpyxl.comments import Comment
                target_cell.comment = Comment(cell.comment.get("text", ""),
                                               cell.comment.get("author", "AIJSON"))
        for merged in sheet.merges:
            ws.merge_cells(merged)
        dims = sheet.dimensions
        if dims.get("freeze_panes"):
            ws.freeze_panes = dims["freeze_panes"]
        if dims.get("auto_filter", {}).get("ref"):
            ws.auto_filter.ref = dims["auto_filter"]["ref"]
        for key, values in dims.get("row_dimensions", {}).items():
            dim = ws.row_dimensions[int(key)]
            dim.height, dim.hidden, dim.outlineLevel = values.get("height"), values.get("hidden", False), values.get("outline_level", 0)
            if values.get("style_id") is not None:
                try:
                    dim._style = book._cell_styles[int(values["style_id"])]
                except (IndexError, ValueError):
                    report.warnings.append(ConversionIssue("ROW_STYLE_NOT_RESTORED",
                        f"Unknown row style {values['style_id']}", path=f"{sheet.name}!{key}"))
        for key, values in dims.get("column_dimensions", {}).items():
            dim = ws.column_dimensions[key]
            dim.width, dim.hidden, dim.outlineLevel = values.get("width"), values.get("hidden", False), values.get("outline_level", 0)
            if values.get("style_id") is not None:
                try:
                    dim._style = book._cell_styles[int(values["style_id"])]
                except (TypeError, ValueError):
                    report.warnings.append(ConversionIssue("COLUMN_STYLE_NOT_RESTORED",
                        f"Unknown column style {values['style_id']}", path=f"{sheet.name}!{key}"))
        for item in sheet.validations:
            try:
                from openpyxl.worksheet.datavalidation import DataValidation
                allowed = {key: value for key, value in item.items()
                           if key in {"type", "operator", "formula1", "formula2", "allow_blank",
                                      "showDropDown", "showInputMessage", "showErrorMessage",
                                      "errorTitle", "error", "promptTitle", "prompt"} and value is not None}
                validation = DataValidation(**allowed)
                ws.add_data_validation(validation)
                if item.get("sqref"):
                    validation.add(item["sqref"])
            except (TypeError, ValueError) as exc:
                report.unsupported.append(ConversionIssue("VALIDATION_NOT_RESTORED",
                    str(exc), path=sheet.name, source_feature="data validation"))
        for defined_name in workbook.defined_names:
            if defined_name.get("local_sheet_id") == sheet_index:
                try:
                    from openpyxl.workbook.defined_name import DefinedName
                    ws.defined_names.add(DefinedName(
                        name=defined_name["name"], attr_text=defined_name["attr_text"]))
                except (KeyError, TypeError, ValueError) as exc:
                    report.unsupported.append(ConversionIssue("DEFINED_NAME_NOT_RESTORED",
                        str(exc), path=sheet.name, source_feature="defined name"))
        for table in sheet.tables:
            try:
                from openpyxl.worksheet.table import Table, TableStyleInfo
                if table.get("table_xml"):
                    ws.add_table(Table.from_tree(ET.fromstring(table["table_xml"])))
                    continue
                name = table.get("display_name") or table.get("name")
                obj = Table(displayName=name, ref=table["ref"])
                if table.get("style"):
                    obj.tableStyleInfo = TableStyleInfo(name=table["style"],
                        showFirstColumn=False, showLastColumn=False,
                        showRowStripes=True, showColumnStripes=False)
                ws.add_table(obj)
            except (KeyError, TypeError, ValueError) as exc:
                report.unsupported.append(ConversionIssue("TABLE_NOT_RESTORED",
                    str(exc), path=sheet.name, source_feature="table"))
    # Excel requires at least one visible worksheet. Keep source visibility when
    # possible, but make the first exported sheet visible if every sheet is hidden.
    if book.worksheets and not any(ws.sheet_state == "visible" for ws in book.worksheets):
        book.worksheets[0].sheet_state = "visible"
        report.transformed.append("first worksheet made visible (Excel workbook requirement)")
    report.preserved.extend(["worksheets", "cell values", "formula expressions",
                             "styles", "merged ranges", "dimensions", "validations", "tables"])
    for part in opaque_parts:
        report.unsupported.append(ConversionIssue(
            "OPAQUE_PART_NOT_RESTORED",
            f"Edited XLSX rebuild does not restore unsupported package part: {part}",
            path=part, source_feature="opaque OOXML package part"))
    if opaque.get("source_package_b64") and not opaque_parts:
        report.preserved.append("no unmodeled OOXML package parts detected at import")
    if strict and not report.lossless:
        raise ValueError("strict XLSX export would lose unsupported features")
    if strict and (report.unsupported or report.warnings):
        details = [issue.code for issue in report.unsupported + report.warnings]
        raise ValueError("strict XLSX export found lossy or unsupported features: " + ", ".join(details))
    book.save(target)
    return report
