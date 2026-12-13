"""Adapters for Google Gemini generateContent-shaped payloads."""
from __future__ import annotations

from typing import Any

from ._common import message, tool_call, tool_result, usage_event


def from_provider(payload: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    candidates = payload.get("candidates") or []
    for candidate in candidates:
        content = candidate.get("content") or {}
        role = content.get("role", "model")
        for part in content.get("parts") or []:
            if "text" in part:
                events.append(message("assistant" if role == "model" else role,
                                      part["text"], "google"))
            elif "functionResponse" in part:
                response = part["functionResponse"]
                events.append(tool_result(response.get("name", "unknown"),
                                          response.get("id", response.get("name", "")),
                                          response.get("response", {}), "google"))
            elif "functionCall" in part:
                call = part["functionCall"]
                events.append(tool_call(call.get("name", "unknown"),
                                        call.get("id", call.get("name", "")),
                                        call.get("args", {}), "google"))
    usage = usage_event("google", payload.get("usageMetadata"))
    if usage:
        events.append(usage)
    return events


def to_provider(events: list[dict[str, Any]]) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    role = "model"
    for event in events:
        if event.get("type") == "message":
            parts.extend({"text": part.get("text", "")} for part in event.get("content", [])
                         if part.get("type") == "text")
        elif event.get("type") == "tool_result":
            role = "user"
            tool = event.get("tool") or {}
            result = next((part.get("value") for part in event.get("content", [])
                           if part.get("type") == "json"), {})
            parts.append({"functionResponse": {"name": tool.get("name", ""),
                                                "id": tool.get("call_id", ""),
                                                "response": result}})
        elif event.get("type") == "tool_call":
            tool = event.get("tool") or {}
            args = next((part.get("value") for part in event.get("content", [])
                         if part.get("type") == "json"), {})
            parts.append({"functionCall": {"name": tool.get("name", ""), "args": args,
                                           "id": tool.get("call_id", "")}})
    return {"contents": [{"role": role, "parts": parts}]}
