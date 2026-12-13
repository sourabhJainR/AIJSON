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
            {"id": "c1", "function": {"name": "search", "arguments": "{\\"q\\":\\"AI\\"}"}}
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
