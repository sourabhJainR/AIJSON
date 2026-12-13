"""Adapters for Anthropic Messages-shaped payloads."""
from __future__ import annotations

from typing import Any

from ._common import message, tool_call, tool_result, usage_event


def from_provider(payload: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for block in payload.get("content") or []:
        kind = block.get("type")
        if kind == "text":
            events.append(message(payload.get("role", "assistant"), block.get("text", ""),
                                  "anthropic"))
        elif kind == "tool_result":
            events.append(tool_result("unknown", block.get("tool_use_id", ""),
                                      block.get("content"), "anthropic"))
        elif kind == "tool_use":
            events.append(tool_call(block.get("name", "unknown"), block.get("id", ""),
                                    block.get("input", {}), "anthropic"))
    usage = usage_event("anthropic", payload.get("usage"))
    if usage:
        events.append(usage)
    return events


def to_provider(events: list[dict[str, Any]]) -> dict[str, Any]:
    role = "assistant"
    content: list[dict[str, Any]] = []
    for event in events:
        if event.get("type") == "message":
            role = (event.get("actor") or {}).get("type", role)
            for part in event.get("content", []):
                if part.get("type") == "text":
                    content.append({"type": "text", "text": part.get("text", "")})
        elif event.get("type") == "tool_result":
            role = "user"
            tool = event.get("tool") or {}
            result = next((part.get("value") for part in event.get("content", [])
                           if part.get("type") == "json"), {})
            content.append({"type": "tool_result", "tool_use_id": tool.get("call_id", ""),
                            "content": result})
        elif event.get("type") == "tool_call":
            tool = event.get("tool") or {}
            args = next((part.get("value") for part in event.get("content", [])
                         if part.get("type") == "json"), {})
            content.append({"type": "tool_use", "id": tool.get("call_id", ""),
                            "name": tool.get("name", ""), "input": args})
    return {"role": role, "content": content}
