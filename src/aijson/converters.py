from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, TextIO

from .models import Document, Record


def _coerce(value: str, mode: str) -> Any:
    if mode == "string" or value == "":
        return value
    if mode in {"json", "auto"}:
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    raise ValueError("coerce must be one of: string, json, auto")


def from_csv(source: str | Path | TextIO, *, delimiter: str = ",", encoding: str = "utf-8",
             coerce: str = "auto", id_column: str | None = None) -> Document:
    close = False
    if isinstance(source, (str, Path)):
        source = open(source, "r", encoding=encoding, newline="")  # noqa: SIM115
        close = True
    try:
        reader = csv.DictReader(source, delimiter=delimiter)
        if not reader.fieldnames:
            return Document(metadata={"source_format": "csv"})
        records = []
        for row_number, row in enumerate(reader, 1):
            data = {key: _coerce(value or "", coerce) for key, value in row.items() if key is not None}
            record_id = str(data.pop(id_column)) if id_column and id_column in data else str(row_number)
            records.append(Record(data, id=record_id))
        return Document(records=records, metadata={"source_format": "csv", "columns": reader.fieldnames})
    finally:
        if close:
            source.close()


def to_csv(document: Document, target: str | Path | TextIO | None = None, *,
           delimiter: str = ",", encoding: str = "utf-8") -> str | None:
    columns = list(dict.fromkeys(key for record in document.records for key in record.data))
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, delimiter=delimiter, extrasaction="ignore")
    writer.writeheader()
    for record in document.records:
        writer.writerow({key: _cell(record.data.get(key)) for key in columns})
    content = buffer.getvalue()
    if target is None:
        return content
    if isinstance(target, (str, Path)):
        Path(target).write_text(content, encoding=encoding, newline="")
    else:
        target.write(content)
    return None


def _cell(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return "" if value is None else str(value)


def from_json(source: str | Path | TextIO, *, encoding: str = "utf-8") -> Document:
    if hasattr(source, "read"):
        payload = json.load(source)
    elif isinstance(source, Path):
        payload = json.loads(source.read_text(encoding=encoding))
    elif isinstance(source, str):
        candidate = Path(source)
        is_path = "\n" not in source and len(source) < 240 and candidate.is_file()
        payload = json.loads(candidate.read_text(encoding=encoding)) if is_path else json.loads(source)
    else:
        raise TypeError("source must be JSON text, a path, or a text stream")
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict) and isinstance(payload.get("records"), list):
        rows = payload["records"]
    elif isinstance(payload, dict):
        rows = [payload]
    else:
        raise TypeError("JSON root must be an object or array of objects")
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError("JSON records must all be objects")
    return Document(records=[Record(row, id=str(i + 1)) for i, row in enumerate(rows)],
                    metadata={"source_format": "json"})


def to_json(document: Document, target: str | Path | TextIO | None = None, *,
            encoding: str = "utf-8", indent: int | None = 2) -> str | None:
    content = json.dumps([record.data for record in document.records], ensure_ascii=False,
                         indent=indent, separators=None if indent is not None else (",", ":"),
                         allow_nan=False)
    if target is None:
        return content
    if isinstance(target, (str, Path)):
        Path(target).write_text(content, encoding=encoding)
    else:
        target.write(content)
    return None


def from_xml(source: str | Path | TextIO, *, encoding: str = "utf-8",
             record_tag: str | None = None) -> Document:
    if hasattr(source, "read"):
        raw = source.read()
    elif isinstance(source, Path):
        raw = source.read_text(encoding=encoding)
    else:
        candidate = Path(source)
        is_path = "<" not in source and "\n" not in source and len(source) < 240 and candidate.is_file()
        raw = candidate.read_text(encoding=encoding) if is_path else source
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", raw, flags=re.IGNORECASE):
        raise ValueError("DTD and entity declarations are not allowed")
    root = ET.fromstring(raw)
    elements = list(root.findall(record_tag)) if record_tag else list(root)
    if not elements:
        elements = [root]
    records = [Record(_element_to_value(element), id=str(i + 1)) for i, element in enumerate(elements)]
    return Document(records=records, metadata={"source_format": "xml", "root_tag": root.tag})


def _element_to_value(element: ET.Element) -> dict[str, Any]:
    value: dict[str, Any] = {}
    if element.attrib:
        value["@attributes"] = dict(element.attrib)
    for child in element:
        child_value = _element_to_value(child)
        item: Any = ((child.text or "").strip()
                     if not child.attrib and len(child) == 0 else child_value)
        if child.tag in value:
            if not isinstance(value[child.tag], list):
                value[child.tag] = [value[child.tag]]
            value[child.tag].append(item)
        else:
            value[child.tag] = item
    text = (element.text or "").strip()
    if text:
        value["#text"] = text
    return value


def to_xml(document: Document, target: str | Path | TextIO | None = None, *,
           root_tag: str = "records", record_tag: str = "record",
           encoding: str = "utf-8") -> str | None:
    root = ET.Element(root_tag)
    for record in document.records:
        node = ET.SubElement(root, record_tag)
        for key, value in record.data.items():
            _value_to_element(node, str(key), value)
    content = ET.tostring(root, encoding="unicode")
    if target is None:
        return content
    if isinstance(target, (str, Path)):
        Path(target).write_text(content, encoding=encoding)
    else:
        target.write(content)
    return None


def _value_to_element(parent: ET.Element, key: str, value: Any) -> None:
    if key == "@attributes" and isinstance(value, dict):
        for name, item in value.items():
            parent.set(str(name), str(item))
        return
    if key == "#text":
        parent.text = str(value)
        return
    values = value if isinstance(value, list) else [value]
    for item in values:
        child = ET.SubElement(parent, key)
        if isinstance(item, dict):
            for nested_key, nested_value in item.items():
                _value_to_element(child, str(nested_key), nested_value)
        elif item is not None:
            child.text = _cell(item)


def from_xlsx(source: str | Path, *, sheet: str | int = 0,
              header_row: int = 1, data_only: bool = False) -> Document:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ImportError("XLSX support requires: pip install aijson[xlsx]") from exc
    workbook = load_workbook(source, read_only=True, data_only=data_only)
    try:
        worksheet = workbook.worksheets[sheet] if isinstance(sheet, int) else workbook[sheet]
        rows = worksheet.iter_rows(min_row=header_row, values_only=True)
        headers = next(rows, ())
        names = [str(value) if value is not None else f"column_{i + 1}" for i, value in enumerate(headers)]
        records = []
        for index, row in enumerate(rows, 1):
            records.append(Record({name: _normalize_xlsx_value(value) for name, value in zip(names, row)}, id=str(index)))
        return Document(records=records, metadata={"source_format": "xlsx", "sheet": worksheet.title})
    finally:
        workbook.close()


def to_xlsx(document: Document, target: str | Path, *, sheet: str = "AIJSON") -> None:
    try:
        from openpyxl import Workbook
    except ImportError as exc:
        raise ImportError("XLSX support requires: pip install aijson[xlsx]") from exc
    columns = list(dict.fromkeys(key for record in document.records for key in record.data))
    workbook = Workbook(write_only=True)
    worksheet = workbook.create_sheet(title=sheet[:31])
    worksheet.append(columns)
    for record in document.records:
        worksheet.append([_cell(record.data.get(key)) for key in columns])
    workbook.save(target)


def from_yaml(source: str | Path | TextIO, *, encoding: str = "utf-8") -> Document:
    """Import YAML using PyYAML safe_load; arbitrary object constructors are disabled."""
    try:
        import yaml
    except ImportError as exc:
        raise ImportError("YAML support requires: pip install aijson[yaml]") from exc
    if hasattr(source, "read"):
        payload = yaml.safe_load(source)
    elif isinstance(source, Path):
        payload = yaml.safe_load(source.read_text(encoding=encoding))
    else:
        candidate = Path(source)
        is_path = "\n" not in source and len(source) < 240 and candidate.is_file()
        raw = candidate.read_text(encoding=encoding) if is_path else source
        payload = yaml.safe_load(raw)
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict) and isinstance(payload.get("records"), list):
        rows = payload["records"]
    elif isinstance(payload, dict):
        rows = [payload]
    else:
        raise TypeError("YAML root must be an object or array of objects")
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError("YAML records must all be objects")
    return Document(records=[Record(row, id=str(i + 1)) for i, row in enumerate(rows)],
                    metadata={"source_format": "yaml"})


def to_yaml(document: Document, target: str | Path | TextIO | None = None, *,
            encoding: str = "utf-8") -> str | None:
    try:
        import yaml
    except ImportError as exc:
        raise ImportError("YAML support requires: pip install aijson[yaml]") from exc
    content = yaml.safe_dump([record.data for record in document.records],
                             allow_unicode=True, sort_keys=False)
    if target is None:
        return content
    if isinstance(target, (str, Path)):
        Path(target).write_text(content, encoding=encoding)
    else:
        target.write(content)
    return None


def _normalize_xlsx_value(value: Any) -> Any:
    if isinstance(value, dt.datetime):
        return {"$type": "datetime", "value": value.isoformat()}
    if isinstance(value, dt.date):
        return {"$type": "date", "value": value.isoformat()}
    if isinstance(value, dt.time):
        return {"$type": "time", "value": value.isoformat()}
    return value


def from_ndjson(source: str | Path | TextIO, *, encoding: str = "utf-8") -> Document:
    """Import ordinary NDJSON: one JSON object per non-empty line."""
    close = False
    if isinstance(source, (str, Path)):
        source = open(source, "r", encoding=encoding)  # noqa: SIM115
        close = True
    try:
        records = []
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid NDJSON on line {line_number}: {exc}") from exc
            if not isinstance(value, dict):
                raise TypeError(f"NDJSON line {line_number} must contain a JSON object")
            records.append(Record(value, id=str(len(records) + 1)))
        return Document(records=records, metadata={"source_format": "ndjson"})
    finally:
        if close:
            source.close()


def to_ndjson(document: Document, target: str | Path | TextIO | None = None, *,
              encoding: str = "utf-8") -> str | None:
    content = "".join(json.dumps(record.data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                      + chr(10) for record in document.records)
    if target is None:
        return content
    if isinstance(target, (str, Path)):
        Path(target).write_text(content, encoding=encoding)
    else:
        target.write(content)
    return None


def from_toon(source: str | Path | TextIO, *, encoding: str = "utf-8") -> Document:
    """Decode TOON into AIJSON records. TOON represents JSON data, not AIJSON envelope metadata."""
    try:
        import toon_format
    except ImportError as exc:
        raise ImportError("TOON support requires: pip install aijson[toon]") from exc
    if hasattr(source, "read"):
        raw = source.read()
    elif isinstance(source, Path):
        raw = source.read_text(encoding=encoding)
    else:
        candidate = Path(source)
        is_path = "\n" not in source and len(source) < 240 and candidate.is_file()
        raw = candidate.read_text(encoding=encoding) if is_path else source
    payload = toon_format.loads(raw)
    rows = payload if isinstance(payload, list) else [payload]
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError("TOON root must be an object or an array of objects")
    return Document(records=[Record(row, id=str(i + 1)) for i, row in enumerate(rows)],
                    metadata={"source_format": "toon"})


def to_toon(document: Document, target: str | Path | TextIO | None = None, *,
            encoding: str = "utf-8", indent_size: int = 2,
            delimiter: str = ",", sort_keys: bool = False) -> str | None:
    """Encode record data as TOON. IDs, context, schema and AIJSON metadata are not in the JSON data model."""
    try:
        import toon_format
    except ImportError as exc:
        raise ImportError("TOON support requires: pip install aijson[toon]") from exc
    content = toon_format.dumps([record.data for record in document.records],
                                indent_size=indent_size, delimiter=delimiter,
                                sort_keys=sort_keys)
    if target is None:
        return content
    if isinstance(target, (str, Path)):
        Path(target).write_text(content, encoding=encoding)
    else:
        target.write(content)
    return None


def convert(source: str | Path, source_format: str, target_format: str,
            target: str | Path | None = None, *,
            source_options: dict[str, Any] | None = None,
            target_options: dict[str, Any] | None = None,
            mode: str = "standard") -> Document | str | None:
    """Convert formats. compact mode selects compact JSON or tab-delimited TOON output."""
    source_format, target_format = source_format.lower(), target_format.lower()
    if mode not in {"standard", "compact"}:
        raise ValueError("mode must be 'standard' or 'compact'")
    source_options = dict(source_options or {})
    target_options = dict(target_options or {})
    if mode == "compact":
        if target_format == "json":
            target_options.setdefault("indent", None)
        elif target_format == "toon":
            target_options.setdefault("delimiter", "\t")
    readers = {"csv": from_csv, "json": from_json, "xml": from_xml, "xlsx": from_xlsx,
               "yaml": from_yaml, "ndjson": from_ndjson, "toon": from_toon}
    writers = {"csv": to_csv, "json": to_json, "xml": to_xml, "xlsx": to_xlsx,
               "yaml": to_yaml, "ndjson": to_ndjson, "toon": to_toon}
    if source_format == "aijson":
        from .codec import loads
        document = loads(Path(source).read_text(encoding="utf-8"))
    elif source_format in readers:
        document = readers[source_format](source, **source_options)
    else:
        raise ValueError(f"Unsupported source format: {source_format}")
    if target_format == "aijson":
        from .codec import dumps
        result = dumps(document)
        if target is not None:
            Path(target).write_text(result, encoding="utf-8")
            return None
        return result
    if target_format not in writers:
        raise ValueError(f"Unsupported target format: {target_format}")
    return writers[target_format](document, target, **target_options)
