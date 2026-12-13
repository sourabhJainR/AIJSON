from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

FORMAT_VERSION = "1.0"


@dataclass(slots=True)
class Record:
    data: dict[str, Any]
    id: str | None = None
    context: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.data, dict):
            raise TypeError("Record.data must be a dictionary")
        if not isinstance(self.context, dict) or not isinstance(self.metadata, dict):
            raise TypeError("context and metadata must be dictionaries")


@dataclass(slots=True)
class Document:
    records: list[Record] = field(default_factory=list)
    id: str | None = None
    schema: dict[str, Any] | None = None
    context: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    version: str = FORMAT_VERSION

    def __post_init__(self) -> None:
        if self.version != FORMAT_VERSION:
            raise ValueError(f"Unsupported AIJSON version: {self.version}")
        if self.schema is not None and not isinstance(self.schema, dict):
            raise TypeError("schema must be a dictionary")
        if not isinstance(self.context, dict) or not isinstance(self.metadata, dict):
            raise TypeError("context and metadata must be dictionaries")
        if not all(isinstance(record, Record) for record in self.records):
            raise TypeError("records must contain Record instances")
