"""Adapters for Google Gemini generateContent payloads."""
from __future__ import annotations

from typing import Any

from ._common import message, tool_call, tool_result, usage_event
from .fidelity import normalize_content_part, preserve_unknown_fields, restore_unknown_fields


def from_provider(payload: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for candidate in payload.get("candidates") or []:
        content = candidate.get("content") or {}
        role = content.get("role", "model")
        parts = []
        for part in content.get("parts") or []:
            if "functionResponse" in part:
                response = part["functionResponse"]
                events.append(tool_result(response.get("name", "unknown"),
                    response.get("id", response.get("name", "")), response.get("response", {}), "google"))
            elif "functionCall" in part:
                call = part["functionCall"]
                events.append(tool_call(call.get("name", "unknown"), call.get("id", call.get("name", "")),
                                        call.get("args", {}), "google"))
            else:
                normalized = normalize_content_part("google", part)
                if normalized:
                    parts.append(normalized)
                elif "inlineData" in part:
                    data = part["inlineData"]
                    parts.append({"type": "audio" if str(data.get("mimeType", "")).startswith("audio/") else "image",
                                  "mime_type": data.get("mimeType"), "data": data.get("data")})
        if parts:
            events.append({"type": "message", "actor": {"type": "assistant" if role == "model" else role},
                           "content": parts, "extensions": {"provider": "google"}})
    usage = usage_event("google", payload.get("usageMetadata"))
    if usage:
        events.append(usage)
    return preserve_unknown_fields(events, payload,
        {"candidates", "usageMetadata", "promptFeedback", "modelVersion", "responseId"}, "google")


def to_provider(events: list[dict[str, Any]]) -> dict[str, Any]:
    parts, role = [], "model"
    for event in events:
        if event.get("type") == "message":
            for part in event.get("content", []):
                if part.get("type") == "text":
                    parts.append({"text": part.get("text", "")})
                elif part.get("type") in {"image", "audio", "video", "file"}:
                    parts.append(part)
        elif event.get("type") == "tool_result":
            role, tool = "user", event.get("tool") or {}
            result = next((p.get("value") for p in event.get("content", []) if p.get("type") == "json"), {})
            parts.append({"functionResponse": {"name": tool.get("name", ""), "id": tool.get("call_id", ""), "response": result}})
        elif event.get("type") == "tool_call":
            tool = event.get("tool") or {}
            args = next((p.get("value") for p in event.get("content", []) if p.get("type") == "json"), {})
            parts.append({"functionCall": {"name": tool.get("name", ""), "args": args, "id": tool.get("call_id", "")}})
    return restore_unknown_fields(events, {"contents": [{"role": role, "parts": parts}]})
