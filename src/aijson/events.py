from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from .models import Record


@dataclass(slots=True)
class Actor:
    type: str
    id: str | None = None
    name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {key: value for key, value in asdict(self).items() if value is not None}


@dataclass(slots=True)
class ContentPart:
    type: str
    text: str | None = None
    value: Any = None
    uri: str | None = None
    mime_type: str | None = None
    name: str | None = None
    encoding: str | None = None
    data: Any = None

    def to_dict(self) -> dict[str, Any]:
        return {key: value for key, value in asdict(self).items() if value is not None}


@dataclass(slots=True)
class Tool:
    name: str
    call_id: str | None = None
    namespace: str | None = None
    provider: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {key: value for key, value in asdict(self).items() if value is not None}


@dataclass(slots=True)
class AIEvent:
    """Canonical provider-neutral AI interaction event."""

    type: str
    id: str | None = None
    timestamp: str | None = None
    actor: Actor | None = None
    conversation_id: str | None = None
    turn_id: str | None = None
    parent_event_id: str | None = None
    sequence: int | None = None
    channel: str | None = None
    content: list[ContentPart] = field(default_factory=list)
    tool: Tool | None = None
    status: str | None = None
    usage: dict[str, Any] | None = None
    extensions: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        validate_event(self)

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"type": self.type}
        for key in ("id", "timestamp", "conversation_id", "turn_id", "parent_event_id",
                    "sequence", "channel", "status", "usage"):
            value = getattr(self, key)
            if value is not None:
                result[key] = value
        if self.actor is not None:
            result["actor"] = self.actor.to_dict()
        if self.content:
            result["content"] = [part.to_dict() for part in self.content]
        if self.tool is not None:
            result["tool"] = self.tool.to_dict()
        if self.extensions:
            result["extensions"] = self.extensions
        return result

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "AIEvent":
        validate_event_dict(value)
        data = dict(value)
        if data.get("actor") is not None:
            data["actor"] = Actor(**data["actor"])
        data["content"] = [ContentPart(**part) for part in data.get("content", [])]
        if data.get("tool") is not None:
            data["tool"] = Tool(**data["tool"])
        return cls(**data)

    def to_record(self, data: dict[str, Any] | None = None) -> Record:
        return Record(data or {}, id=self.id, metadata={"event": self.to_dict()})

    @classmethod
    def from_record(cls, record: Record) -> "AIEvent":
        event = record.metadata.get("event")
        if not isinstance(event, dict):
            raise ValueError("record does not contain an AIJSON event")
        result = cls.from_dict(event)
        if result.id is None:
            result.id = record.id
        return result


def validate_event_dict(value: dict[str, Any]) -> None:
    if not isinstance(value, dict):
        raise TypeError("event must be an object")
    if not isinstance(value.get("type"), str) or not value["type"].strip():
        raise ValueError("event.type must be a non-empty string")
    if "sequence" in value and (not isinstance(value["sequence"], int)
                                or isinstance(value["sequence"], bool) or value["sequence"] < 0):
        raise ValueError("event.sequence must be a non-negative integer")
    if "timestamp" in value:
        try:
            datetime.fromisoformat(value["timestamp"].replace("Z", "+00:00"))
        except (AttributeError, ValueError) as exc:
            raise ValueError("event.timestamp must be an RFC 3339 timestamp") from exc
    if "actor" in value and value["actor"] is not None:
        if not isinstance(value["actor"], dict) or not isinstance(value["actor"].get("type"), str):
            raise ValueError("event.actor must be an object with a type")
    if "content" in value:
        if not isinstance(value["content"], list):
            raise ValueError("event.content must be an array")
        for index, part in enumerate(value["content"]):
            if not isinstance(part, dict) or not isinstance(part.get("type"), str):
                raise ValueError(f"event.content[{index}] must be an object with a type")
    if "tool" in value and value["tool"] is not None:
        if not isinstance(value["tool"], dict) or not isinstance(value["tool"].get("name"), str):
            raise ValueError("event.tool must be an object with a name")
    for key in ("usage", "extensions"):
        if key in value and not isinstance(value[key], dict):
            raise ValueError(f"event.{key} must be an object")


def validate_event(event: AIEvent) -> None:
    validate_event_dict(event.to_dict())
    if event.type == "tool_call" and event.tool is None:
        raise ValueError("tool_call events require tool metadata")
    if event.type == "tool_result" and (event.tool is None or not event.tool.call_id):
        raise ValueError("tool_result events require tool.call_id for correlation")


def validate_events(events: list[AIEvent], *, require_tool_pairs: bool = False) -> None:
    seen_calls: set[str] = set()
    seen_ids: set[str] = set()
    for event in events:
        validate_event(event)
        if event.id:
            if event.id in seen_ids:
                raise ValueError(f"duplicate event id: {event.id}")
            seen_ids.add(event.id)
        if event.type == "tool_call" and event.tool and event.tool.call_id:
            if event.tool.call_id in seen_calls:
                raise ValueError(f"duplicate tool call id: {event.tool.call_id}")
            seen_calls.add(event.tool.call_id)
        if event.type == "tool_result" and event.tool and event.tool.call_id:
            if event.tool.call_id not in seen_calls:
                raise ValueError(f"tool result has no preceding call: {event.tool.call_id}")
            seen_calls.remove(event.tool.call_id)
    if require_tool_pairs and seen_calls:
        raise ValueError(f"tool calls missing results: {', '.join(sorted(seen_calls))}")
