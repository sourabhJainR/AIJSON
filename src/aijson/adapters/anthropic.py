"""Adapters for Anthropic Messages payloads."""
from __future__ import annotations

from typing import Any

from ._common import message, tool_call, tool_result, usage_event
from .fidelity import normalize_content_part, preserve_unknown_fields, restore_unknown_fields


def from_provider(payload: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    parts = []
    for block in payload.get("content") or []:
        kind = block.get("type")
        if kind == "text":
            parts.append({"type": "text", "text": block.get("text", "")})
        elif kind in {"image", "document"}:
            normalized = normalize_content_part("anthropic", block)
            if normalized:
                parts.append(normalized)
        elif kind == "tool_result":
            events.append(tool_result("unknown", block.get("tool_use_id", ""), block.get("content"), "anthropic"))
        elif kind == "tool_use":
            events.append(tool_call(block.get("name", "unknown"), block.get("id", ""), block.get("input", {}), "anthropic"))
    if parts:
        events.insert(0, {"type": "message", "actor": {"type": payload.get("role", "assistant")},
                          "content": parts, "extensions": {"provider": "anthropic"}})
    usage = usage_event("anthropic", payload.get("usage"))
    if usage:
        events.append(usage)
    return preserve_unknown_fields(events, payload,
        {"id", "type", "role", "model", "content", "stop_reason", "stop_sequence", "usage"}, "anthropic")


def to_provider(events: list[dict[str, Any]]) -> dict[str, Any]:
    role, content = "assistant", []
    for event in events:
        if event.get("type") == "message":
            role = (event.get("actor") or {}).get("type", role)
            for part in event.get("content", []):
                if part.get("type") == "text":
                    content.append({"type": "text", "text": part.get("text", "")})
                elif part.get("type") in {"image", "audio", "video", "file"}:
                    content.append(part)
        elif event.get("type") == "tool_result":
            role, tool = "user", event.get("tool") or {}
            result = next((p.get("value") for p in event.get("content", []) if p.get("type") == "json"), {})
            content.append({"type": "tool_result", "tool_use_id": tool.get("call_id", ""), "content": result})
        elif event.get("type") == "tool_call":
            tool = event.get("tool") or {}
            args = next((p.get("value") for p in event.get("content", []) if p.get("type") == "json"), {})
            content.append({"type": "tool_use", "id": tool.get("call_id", ""), "name": tool.get("name", ""), "input": args})
    return restore_unknown_fields(events, {"role": role, "content": content})
