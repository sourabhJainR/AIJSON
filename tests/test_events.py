import pytest

from aijson import AIEvent, Actor, ContentPart, Tool, validate_event_dict, validate_events
from aijson.adapters import anthropic, google, openai


def test_event_round_trip_to_record():
    event = AIEvent(type="message", id="e1", actor=Actor("assistant"),
                    content=[ContentPart("text", text="hello")])
    restored = AIEvent.from_record(event.to_record())
    assert restored.to_dict() == event.to_dict()


def test_tool_event_validation_and_pairing():
    call = AIEvent(type="tool_call", actor=Actor("assistant"),
                   tool=Tool("lookup", call_id="c1"))
    result = AIEvent(type="tool_result", actor=Actor("tool"),
                     tool=Tool("lookup", call_id="c1"))
    validate_events([call, result], require_tool_pairs=True)
    with pytest.raises(ValueError, match="preceding call"):
        validate_events([result])


def test_event_validation_rejects_bad_sequence_and_content():
    with pytest.raises(ValueError):
        validate_event_dict({"type": "message", "sequence": -1})
    with pytest.raises(ValueError):
        validate_event_dict({"type": "message", "content": ["not-a-part"]})


def test_openai_round_trip_message_and_tool():
    canonical = [{"type": "message", "actor": {"type": "assistant"},
                  "content": [{"type": "text", "text": "hello"}]},
                 {"type": "tool_call", "tool": {"name": "search", "call_id": "c1"},
                  "content": [{"type": "json", "value": {"q": "AI"}}]}]
    provider = openai.to_provider(canonical)
    restored = openai.from_provider({"choices": [{"message": {
        "role": "assistant", "content": "hello", "tool_calls": [
            {"id": "c1", "function": {"name": "search", "arguments": '{"q":"AI"}'}}
        ]}}]})
    assert provider["messages"][0]["content"] == "hello"
    assert [e["type"] for e in restored] == ["message", "tool_call"]


def test_anthropic_and_google_adapters():
    a = anthropic.from_provider({"role": "assistant", "content": [
        {"type": "text", "text": "hi"},
        {"type": "tool_use", "id": "t1", "name": "search", "input": {"q": "x"}}]})
    g = google.from_provider({"candidates": [{"content": {"role": "model", "parts": [
        {"text": "hi"}, {"functionCall": {"name": "search", "id": "g1", "args": {"q": "x"}}}
    ]}}]})
    assert [e["type"] for e in a] == ["message", "tool_call"]
    assert [e["type"] for e in g] == ["message", "tool_call"]
    assert anthropic.to_provider(a)["content"][0]["text"] == "hi"
    assert google.to_provider(g)["contents"][0]["parts"][0]["text"] == "hi"


def test_tool_results_convert_in_both_directions():
    openai_events = openai.from_provider({"choices": [{"message": {
        "role": "tool", "tool_call_id": "c1", "name": "search", "content": "{\\"ok\\":true}"
    }}]})
    assert openai_events[0]["type"] == "tool_result"
    assert openai.to_provider(openai_events)["messages"][0]["role"] == "tool"

    anthropic_events = anthropic.from_provider({"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "a1", "content": {"ok": True}}
    ]})
    assert anthropic_events[0]["type"] == "tool_result"
    assert anthropic.to_provider(anthropic_events)["content"][0]["type"] == "tool_result"

    google_events = google.from_provider({"candidates": [{"content": {"role": "user", "parts": [
        {"functionResponse": {"name": "search", "id": "g1", "response": {"ok": True}}}
    ]}}]})
    assert google_events[0]["type"] == "tool_result"
    assert "functionResponse" in google.to_provider(google_events)["contents"][0]["parts"][0]


def test_provider_registry_exposes_builtins():
    from aijson.adapters import from_provider, get_adapter, to_provider
    assert get_adapter("OpenAI") is openai
    canonical = from_provider("anthropic", {"role": "assistant", "content": [
        {"type": "text", "text": "hello"}
    ]})
    assert canonical[0]["type"] == "message"
    assert to_provider("google", canonical)["contents"][0]["parts"][0]["text"] == "hello"
