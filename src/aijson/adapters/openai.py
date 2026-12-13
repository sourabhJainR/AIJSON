"""Adapters for OpenAI Chat Completions and Responses payloads."""
from __future__ import annotations

import json
from typing import Any

from ._common import message, tool_call, tool_result, usage_event
from .fidelity import normalize_content_part, preserve_unknown_fields, provider_content_part, restore_unknown_fields


def _append_content(events: list[dict[str, Any]], role: str, content: Any) -> None:
    if isinstance(content, str) and content:
        events.append(message(role, content, "openai"))
    elif isinstance(content, list):
        parts = [normalize_content_part("openai", part) for part in content if isinstance(part, dict)]
        parts = [part for part in parts if part is not None]
        if parts:
            events.append({"type": "message", "actor": {"type": role}, "content": parts,
                           "extensions": {"provider": "openai"}})


def from_provider(payload: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for choice in payload.get("choices") or []:
        msg = choice.get("message") or {}
        role, content = msg.get("role", "assistant"), msg.get("content")
        if role == "tool":
            events.append(tool_result(msg.get("name", "tool"), msg.get("tool_call_id", ""), content, "openai"))
        else:
            _append_content(events, role, content)
        for call in msg.get("tool_calls") or []:
            fn, raw = call.get("function") or {}, (call.get("function") or {}).get("arguments", "{}")
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except json.JSONDecodeError:
                args = {"_raw_arguments": raw}
            events.append(tool_call(fn.get("name", "unknown"), call.get("id", ""), args, "openai"))
    for item in payload.get("output") or []:
        if item.get("type") == "message":
            _append_content(events, item.get("role", "assistant"), item.get("content") or [])
        elif item.get("type") == "function_call_output":
            events.append(tool_result("unknown", item.get("call_id", ""), item.get("output"), "openai"))
        elif item.get("type") == "function_call":
            raw = item.get("arguments", "{}")
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except json.JSONDecodeError:
                args = {"_raw_arguments": raw}
            events.append(tool_call(item.get("name", "unknown"), item.get("call_id", item.get("id", "")), args, "openai"))
    usage = usage_event("openai", payload.get("usage"))
    if usage:
        events.append(usage)
    return preserve_unknown_fields(events, payload,
        {"id", "object", "created", "model", "choices", "output", "usage", "status", "error",
         "incomplete_details", "previous_response_id", "instructions", "tools", "tool_choice",
         "parallel_tool_calls", "max_output_tokens", "temperature", "top_p", "metadata"}, "openai")


def to_provider(events: list[dict[str, Any]], *, api: str = "chat_completions") -> dict[str, Any]:
    messages, tools, outputs = [], [], []
    for event in events:
        if event.get("type") == "message":
            role = (event.get("actor") or {}).get("type", "assistant")
            parts = event.get("content", [])
            text = "".join(p.get("text", "") for p in parts if p.get("type") == "text")
            media = [provider_content_part(p, "openai") for p in parts if p.get("type") != "text"]
            messages.append({"role": role, "content": text if not media else
                             ([{"type": "text", "text": text}] if text else []) + media})
        elif event.get("type") == "tool_result":
            tool = event.get("tool") or {}
            result = next((p.get("value") for p in event.get("content", []) if p.get("type") == "json"), {})
            outputs.append({"role": "tool", "tool_call_id": tool.get("call_id", ""),
                            "name": tool.get("name", "tool"), "content": json.dumps(result)})
        elif event.get("type") == "tool_call":
            tool = event.get("tool") or {}
            args = next((p.get("value") for p in event.get("content", []) if p.get("type") == "json"), {})
            tools.append({"id": tool.get("call_id", ""), "type": "function",
                          "function": {"name": tool.get("name", ""), "arguments": json.dumps(args, separators=(",", ":"))}})
    if api == "responses":
        output = [{"type": "message", "role": m["role"],
                   "content": [{"type": "input_text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"]}
                  for m in messages]
        output.extend({"type": "function_call_output", "call_id": t["tool_call_id"], "output": t["content"]} for t in outputs)
        output.extend({"type": "function_call", "call_id": t["id"], "name": t["function"]["name"],
                       "arguments": t["function"]["arguments"]} for t in tools)
        result = {"input": output}
    else:
        if api != "chat_completions":
            raise ValueError("api must be 'chat_completions' or 'responses'")
        if tools:
            messages.append({"role": "assistant", "tool_calls": tools})
        messages.extend(outputs)
        result = {"messages": messages}
    return restore_unknown_fields(events, result)
