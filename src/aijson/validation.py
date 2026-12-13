from __future__ import annotations

from typing import Any

from .models import Document


class SchemaValidationError(ValueError):
    """Raised when a record does not satisfy the document JSON Schema."""


def validate(document: Document, *, raise_on_error: bool = True) -> list[str]:
    """Validate every record against document.schema using optional jsonschema."""
    if document.schema is None:
        return []
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:
        raise ImportError("Schema validation requires: pip install aijson[schema]") from exc
    validator = Draft202012Validator(document.schema)
    errors: list[str] = []
    for index, record in enumerate(document.records, 1):
        for error in validator.iter_errors(record.data):
            location = ".".join(str(part) for part in error.absolute_path) or "<root>"
            identity = record.id or str(index)
            errors.append(f"record {identity}, {location}: {error.message}")
    if errors and raise_on_error:
        raise SchemaValidationError("\n".join(errors))
    return errors
