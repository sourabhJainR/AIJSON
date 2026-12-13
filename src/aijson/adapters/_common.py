from __future__ import annotations

from typing import Any

from ..events import AIEvent, Actor, ContentPart, Tool


def usage_event(provider: str, usage: dict[str, Any] | None) -> dict[str, Any] | None:
    if not usage:
        return None
    normalized = {"provider_reported": True}
    for source, target in (("input_tokens", "input_tokens"), ("prompt_tokens", "input_tokens"),
                           ("output_tokens", "output_tokens"), ("completion_tokens", "output_tokens"),
                           ("total_tokens", "total_tokens"), ("cached_tokens", "cached_input_tokens"), ("promptTokenCount", "input_tokens"),\n                           ("candidatesTokenCount", "output_tokens"), ("totalTokenCount", "total_tokens"),\n                           ("cachedContentTokenCount", "cached_input_tokens")):
        if source in usage and target not in normalized:
            normalized[target] = usage[source]
    if "input_tokens" in normalized and "output_tokens" in normalized:
        normalized.setdefault("total_tokens", normalized["input_tokens"] + normalized["output_tokens"])
    return AIEvent(type="usage", actor=Actor("service", name=provider),
                   usage=normalized, extensions={"provider": provider}).to_dict()


def message(role: str, text: str, provider: str, *, channel: str = "output") -> dict[str, Any]:
    return AIEvent(type="message", actor=Actor(role),
                   content=[ContentPart("text", text=text)], channel=channel,
                   extensions={"provider": provider}).to_dict()


def tool_call(name: str, call_id: str, arguments: Any, provider: str) -> dict[str, Any]:
    return AIEvent(type="tool_call", actor=Actor("assistant"),
                   tool=Tool(name=name, call_id=call_id, provider=provider),
                   content=[ContentPart("json", value=arguments)],
                   status="requested", extensions={"provider": provider}).to_dict()


def tool_result(name: str, call_id: str, result: Any, provider: str) -> dict[str, Any]:
    return AIEvent(type="tool_result", actor=Actor("tool"),
                   tool=Tool(name=name, call_id=call_id, provider=provider),
                   content=[ContentPart("json", value=result)],
                   status="succeeded", extensions={"provider": provider}).to_dict()
