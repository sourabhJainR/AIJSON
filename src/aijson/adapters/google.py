"""Adapters for Google Gemini generateContent payloads."""
from __future__ import annotations

from ._common import tool_call, tool_result, usage_event
from .fidelity import normalize_content_part, preserve_unknown_fields, provider_content_part, restore_unknown_fields


def from_provider(payload: dict) -> list[dict]:
    events: list[dict] = []
    for candidate in payload.get("candidates") or []:
        content = candidate.get("content") or {}
        role = content.get("role", "model")
        parts = []

        def flush_message() -> None:
            if parts:
                events.append({"type": "message",
                    "actor": {"type": "assistant" if role == "model" else role},
                    "content": list(parts), "extensions": {"provider": "google"}})
                parts.clear()

        for part in content.get("parts") or []:
            if "functionResponse" in part:
                flush_message()
                response = part["functionResponse"]
                events.append(tool_result(response.get("name", "unknown"),
                    response.get("id", response.get("name", "")), response.get("response", {}), "google"))
            elif "functionCall" in part:
                flush_message()
                call = part["functionCall"]
                events.append(tool_call(call.get("name", "unknown"), call.get("id", call.get("name", "")),
                                        call.get("args", {}), "google"))
            else:
                normalized = normalize_content_part("google", part)
                if normalized:
                    parts.append(normalized)
        flush_message()
    usage = usage_event("google", payload.get("usageMetadata"))
    if usage:
        events.append(usage)
    return preserve_unknown_fields(events, payload,
        {"candidates", "usageMetadata", "promptFeedback", "modelVersion", "responseId"}, "google")


def to_provider(events: list[dict]) -> dict:
    parts, role = [], "model"
    for event in events:
        if event.get("type") == "message":
            for part in event.get("content", []):
                if part.get("type") == "text":
                    raw = provider_content_part(part, "google")
                    parts.append(raw if raw.get("text") is not None else {"text": part.get("text", "")})
                elif part.get("type") in {"image", "audio", "video", "file"}:
                    parts.append(provider_content_part(part, "google"))
        elif event.get("type") == "tool_result":
            role, tool = "user", event.get("tool") or {}
            result = next((p.get("value") for p in event.get("content", []) if p.get("type") == "json"), {})
            parts.append({"functionResponse": {"name": tool.get("name", ""), "id": tool.get("call_id", ""), "response": result}})
        elif event.get("type") == "tool_call":
            tool = event.get("tool") or {}
            args = next((p.get("value") for p in event.get("content", []) if p.get("type") == "json"), {})
            parts.append({"functionCall": {"name": tool.get("name", ""), "args": args, "id": tool.get("call_id", "")}})
    return restore_unknown_fields(events, {"contents": [{"role": role, "parts": parts}]})
