"""Incremental adapters for provider SSE and chunk streams."""
from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from itertools import chain
from typing import Any

from ._common import message, tool_call, usage_event


def iter_sse_data(chunks: Iterable[str | bytes]) -> Iterator[dict[str, Any]]:
    """Decode SSE data frames from arbitrarily split text/byte chunks."""
    buffer, data_lines = "", []
    for chunk in chunks:
        buffer += chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk
        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            line = line.rstrip("\r")
            if not line:
                if data_lines:
                    data = "\n".join(data_lines)
                    data_lines.clear()
                    if data != "[DONE]":
                        yield json.loads(data)
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
    if buffer.strip() and buffer.strip().startswith("data:"):
        data_lines.append(buffer.strip()[5:].lstrip())
    if data_lines:
        data = "\n".join(data_lines)
        if data != "[DONE]":
            yield json.loads(data)


def from_stream(provider: str, chunks: Iterable[str | bytes | dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Yield canonical delta events; tool argument fragments remain inert text."""
    name = provider.strip().lower()
    if name not in {"openai", "anthropic", "google", "gemini"}:
        raise ValueError(f"unsupported streaming provider: {provider}")
    iterator = iter(chunks)
    first = next(iterator, None)
    if first is None:
        return
    combined = chain((first,), iterator)
    decoded = combined if isinstance(first, dict) else iter_sse_data(combined)  # type: ignore[arg-type]
    for chunk in decoded:
        if name == "openai":
            kind = chunk.get("type")
            if kind == "response.output_text.delta":
                event = message("assistant", chunk.get("delta", ""), "openai", channel="delta")
                event["extensions"]["stream"] = {"delta": True, "response_id": chunk.get("response_id")}
                yield event
            elif kind == "response.function_call_arguments.delta":
                yield {"type": "tool_call", "actor": {"type": "assistant"},
                       "tool": {"name": "", "call_id": chunk.get("item_id", "")},
                       "status": "partial", "content": [{"type": "text", "text": chunk.get("delta", "")}],
                       "extensions": {"provider": "openai", "stream": {"delta": True}}}
            elif kind == "response.completed":
                response_usage = (chunk.get("response") or {}).get("usage")
                usage = usage_event("openai", response_usage)
                if usage:
                    yield usage
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                if isinstance(delta.get("content"), str) and delta["content"]:
                    event = message("assistant", delta["content"], "openai", channel="delta")
                    event["extensions"]["stream"] = {"delta": True, "finish_reason": choice.get("finish_reason")}
                    yield event
                for call in delta.get("tool_calls") or []:
                    fn = call.get("function") or {}
                    yield {"type": "tool_call", "actor": {"type": "assistant"},
                           "tool": {"name": fn.get("name", ""), "call_id": call.get("id", "")},
                           "status": "partial", "content": [{"type": "text", "text": fn.get("arguments", "")}],
                           "extensions": {"provider": "openai", "stream": {"delta": True, "index": call.get("index")}}}
            usage = usage_event("openai", chunk.get("usage"))
            if usage:
                yield usage
        elif name == "anthropic":
            kind = chunk.get("type")
            if kind == "message_start":
                usage = usage_event("anthropic", (chunk.get("message") or {}).get("usage"))
                if usage:
                    yield usage
            elif kind == "content_block_delta":
                delta = chunk.get("delta") or {}
                if delta.get("type") == "text_delta":
                    event = message("assistant", delta.get("text", ""), "anthropic", channel="delta")
                    event["extensions"]["stream"] = {"delta": True, "index": chunk.get("index")}
                    yield event
                elif delta.get("type") == "input_json_delta":
                    yield {"type": "tool_call", "actor": {"type": "assistant"},
                           "tool": {"name": "", "call_id": str(chunk.get("index", ""))},
                           "status": "partial", "content": [{"type": "text", "text": delta.get("partial_json", "")}],
                           "extensions": {"provider": "anthropic", "stream": {"delta": True, "index": chunk.get("index")}}}
            elif kind == "message_delta":
                usage = usage_event("anthropic", chunk.get("usage"))
                if usage:
                    yield usage
            elif kind == "content_block_start":
                block = chunk.get("content_block") or {}
                if block.get("type") == "tool_use":
                    yield {"type": "tool_call", "actor": {"type": "assistant"},
                           "tool": {"name": block.get("name", ""), "call_id": block.get("id", "")},
                           "status": "started", "content": [{"type": "json", "value": block.get("input", {})}],
                           "extensions": {"provider": "anthropic", "stream": {"index": chunk.get("index")}}}
        else:
            for candidate in chunk.get("candidates") or []:
                for part in (candidate.get("content") or {}).get("parts") or []:
                    if isinstance(part.get("text"), str):
                        event = message("assistant", part["text"], "google", channel="delta")
                        event["extensions"]["stream"] = {"delta": True}
                        yield event
                    elif "functionCall" in part:
                        call = part["functionCall"]
                        yield tool_call(call.get("name", "unknown"), call.get("id", call.get("name", "")),
                                        call.get("args", {}), "google")
            usage = usage_event("google", chunk.get("usageMetadata"))
            if usage:
                yield usage


def to_stream(provider: str, events: Iterable[dict[str, Any]]) -> Iterator[str]:
    """Encode canonical message/usage events as provider-shaped SSE frames."""
    name = provider.strip().lower()
    for event in events:
        if event.get("type") == "message":
            text_value = "".join(p.get("text", "") for p in event.get("content", []) if p.get("type") == "text")
            if name == "openai":
                payload = {"choices": [{"delta": {"content": text_value}, "finish_reason": None}]}
            elif name == "anthropic":
                payload = {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text_value}}
            elif name in {"google", "gemini"}:
                payload = {"candidates": [{"content": {"role": "model", "parts": [{"text": text_value}]}}]}
            else:
                raise ValueError(f"unsupported streaming provider: {provider}")
            yield "data: " + json.dumps(payload, separators=(",", ":")) + "\n\n"
        elif event.get("type") == "usage":
            usage = event.get("usage") or {}
            if name == "openai":
                payload = {"choices": [], "usage": {"prompt_tokens": usage.get("input_tokens", 0),
                           "completion_tokens": usage.get("output_tokens", 0), "total_tokens": usage.get("total_tokens", 0)}}
            elif name == "anthropic":
                payload = {"type": "message_delta", "usage": {"input_tokens": usage.get("input_tokens", 0),
                           "output_tokens": usage.get("output_tokens", 0)}}
            elif name in {"google", "gemini"}:
                payload = {"usageMetadata": {"promptTokenCount": usage.get("input_tokens", 0),
                           "candidatesTokenCount": usage.get("output_tokens", 0), "totalTokenCount": usage.get("total_tokens", 0)}}
            else:
                raise ValueError(f"unsupported streaming provider: {provider}")
            yield "data: " + json.dumps(payload, separators=(",", ":")) + "\n\n"
    if name == "openai":
        yield "data: [DONE]\n\n"
