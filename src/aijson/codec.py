from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any, TextIO

from .models import Document, FORMAT_VERSION, Record


class AIJSONError(ValueError):
    """Base exception for invalid AIJSON streams."""


class AIJSONDecodeError(AIJSONError):
    """Raised when an AIJSON stream cannot be decoded."""


def _json_line(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def iter_records(source: str | TextIO) -> Iterator[Record]:
    """Yield records from a path-like string containing AIJSON or an open text stream."""
    close = False
    if isinstance(source, str):
        source = open(source, "r", encoding="utf-8")  # noqa: SIM115
        close = True
    try:
        header_seen = False
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AIJSONDecodeError(f"Invalid JSON on line {line_number}: {exc}") from exc
            if not isinstance(item, dict) or item.get("$aijson") != FORMAT_VERSION:
                raise AIJSONDecodeError(f"Invalid AIJSON envelope on line {line_number}")
            kind = item.get("kind")
            if not header_seen:
                if kind != "document":
                    raise AIJSONDecodeError("The first envelope must have kind=document")
                header_seen = True
                continue
            if kind == "record":
                reserved = {"$aijson", "kind", "id", "context", "data"}
                if "data" not in item or not isinstance(item["data"], dict):
                    raise AIJSONDecodeError(f"Record data must be an object on line {line_number}")
                extra = {k: v for k, v in item.items() if k not in reserved}
                yield Record(item["data"], item.get("id"), item.get("context", {}), extra)
            elif kind == "footer":
                break
            elif kind == "document":
                raise AIJSONDecodeError("A document header may appear only once")
            else:
                raise AIJSONDecodeError(f"Unknown envelope kind on line {line_number}: {kind!r}")
        if not header_seen:
            raise AIJSONDecodeError("Empty stream: missing document header")
    finally:
        if close:
            source.close()


def loads(text: str) -> Document:
    """Decode a complete AIJSON stream into a Document."""
    import io

    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise AIJSONDecodeError("Empty stream: missing document header")
    try:
        header = json.loads(lines[0])
    except json.JSONDecodeError as exc:
        raise AIJSONDecodeError(f"Invalid document header: {exc}") from exc
    if not isinstance(header, dict) or header.get("$aijson") != FORMAT_VERSION or header.get("kind") != "document":
        raise AIJSONDecodeError("First line must be an AIJSON 1.0 document envelope")
    records = list(iter_records(io.StringIO(text)))
    reserved = {"$aijson", "kind", "id", "schema", "context"}
    metadata = {k: v for k, v in header.items() if k not in reserved}
    return Document(records, header.get("id"), header.get("schema"), header.get("context", {}), metadata)


def dumps(document: Document, *, include_footer: bool = False) -> str:
    """Serialize a Document as UTF-8-compatible JSON Lines text."""
    if not isinstance(document, Document):
        raise TypeError("dumps expects a Document")
    header: dict[str, Any] = {"$aijson": FORMAT_VERSION, "kind": "document"}
    if document.id is not None:
        header["id"] = document.id
    if document.schema is not None:
        header["schema"] = document.schema
    if document.context:
        header["context"] = document.context
    if {"$aijson", "kind", "id", "schema", "context"} & document.metadata.keys():
        raise AIJSONError("Document metadata cannot override reserved envelope fields")
    header.update(document.metadata)
    lines = [_json_line(header)]
    for record in document.records:
        envelope: dict[str, Any] = {"$aijson": FORMAT_VERSION, "kind": "record"}
        if record.id is not None:
            envelope["id"] = record.id
        if record.context:
            envelope["context"] = record.context
        if {"$aijson", "kind", "id", "context", "data"} & record.metadata.keys():
            raise AIJSONError("Record metadata cannot override reserved envelope fields")
        envelope.update(record.metadata)
        envelope["data"] = record.data
        lines.append(_json_line(envelope))
    if include_footer:
        lines.append(_json_line({"$aijson": FORMAT_VERSION, "kind": "footer", "count": len(document.records)}))
    return "\n".join(lines) + "\n"


def write_records(document: Document, target: TextIO) -> None:
    """Write a document incrementally to an open text stream."""
    target.write(dumps(document))


def iter_encode(document: Document) -> Iterator[str]:
    """Yield serialized lines without building one large output string."""
    header = {"$aijson": FORMAT_VERSION, "kind": "document"}
    if document.id is not None:
        header["id"] = document.id
    if document.schema is not None:
        header["schema"] = document.schema
    if document.context:
        header["context"] = document.context
    if {"$aijson", "kind", "id", "schema", "context"} & document.metadata.keys():
        raise AIJSONError("Document metadata cannot override reserved envelope fields")
    header.update(document.metadata)
    yield _json_line(header) + "\n"
    for record in document.records:
        envelope = {"$aijson": FORMAT_VERSION, "kind": "record"}
        if record.id is not None:
            envelope["id"] = record.id
        if record.context:
            envelope["context"] = record.context
        if {"$aijson", "kind", "id", "context", "data"} & record.metadata.keys():
            raise AIJSONError("Record metadata cannot override reserved envelope fields")
        envelope.update(record.metadata)
        envelope["data"] = record.data
        yield _json_line(envelope) + "\n"
