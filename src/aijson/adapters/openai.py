"""Adapters for OpenAI Chat Completions and Responses-shaped payloads."""
from __future__ import annotations

import json
from typing import Any

from ._common import message, tool_call, usage_event


def from_provider(payload: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    # Chat Completions response
    choices = payload.get("choices") or []
    for choice in choices:
        msg = choice.get("message") or {}
        role = msg.get("role", "assistant")
        content = msg.get("content")
        if isinstance(content, str) and content:
            events.append(message(role, content, "openai"))
        for call in msg.get("tool_calls") or []:
            fn = call.get("function") or {}
            raw = fn.get("arguments", "{}")
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except json.JSONDecodeError:
                args = {"_raw_arguments": raw}
            events.append(tool_call(fn.get("name", "unknown"), call.get("id", ""),
                                    args, "openai"))
    # Responses API output items
    for item in payload.get("output") or []:
        kind = item.get("type")
        if kind == "message":
            for part in item.get("content") or []:
                if part.get("type") in ("output_text", "text"):
                    events.append(message(item.get("role", "assistant"),
                                          part.get("text", ""), "openai"))
        elif kind == "function_call":
            raw = item.get("arguments", "{}")
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except json.JSONDecodeError:
                args = {"_raw_arguments": raw}
            events.append(tool_call(item.get("name", "unknown"),
                                    item.get("call_id", item.get("id", "")), args, "openai"))
    usage = usage_event("openai", payload.get("usage"))
    if usage:
        events.append(usage)
    return events


def to_provider(events: list[dict[str, Any]], *, api: str = "chat_completions") -> dict[str, Any]:
    messages: list[dict[str, Any]] = []
    tools: list[dict[str, Any]] = []
    for event in events:
        if event.get("type") == "message":
            role = (event.get("actor") or {}).get("type", "assistant")
            text = "".join(part.get("text", "") for part in event.get("content", [])
                           if part.get("type") == "text")
            messages.append({"role": role, "content": text})
        elif event.get("type") == "tool_call":
            tool = event.get("tool") or {}
            args = next((part.get("value") for part in event.get("content", [])
                         if part.get("type") == "json"), {})
            tools.append({"id": tool.get("call_id", ""), "type": "function",
                          "function": {"name": tool.get("name", ""),
                                       "arguments": json.dumps(args, separators=(",", ":"))}})
    if api == "responses":
        output = []
        for item in messages:
            output.append({"type": "message", "role": item["role"],
                           "content": [{"type": "input_text", "text": item["content"]}]})
        output.extend({"type": "function_call", "call_id": t["id"],
                       "name": t["function"]["name"], "arguments": t["function"]["arguments"]}
                      for t in tools)
        return {"input": output}
    if api != "chat_completions":
        raise ValueError("api must be 'chat_completions' or 'responses'")
    if tools:
        messages.append({"role": "assistant", "tool_calls": tools})
    return {"messages": messages}
