import json

from aijson.adapters.streaming import from_stream, iter_sse_data, to_stream


def test_sse_decoder_handles_arbitrary_chunk_boundaries_and_done():
    raw = 'data: {"choices":[{"delta":{"content":"hi"}}]}\r\n\r\ndata: [DONE]\n\n'
    chunks = [raw[:9], raw[9:24], raw[24:39], raw[39:]]
    assert list(iter_sse_data(chunks)) == [{"choices": [{"delta": {"content": "hi"}}]}]


def test_openai_stream_yields_text_and_tool_argument_deltas():
    chunks = [
        {"choices": [{"delta": {"content": "hel"}, "finish_reason": None}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1",
          "function": {"name": "lookup", "arguments": "{\\"q\\""}}]}, "finish_reason": None}]}
    ]
    events = list(from_stream("openai", chunks))
    assert events[0]["content"][0]["text"] == "hel"
    assert events[1]["type"] == "tool_call"
    assert events[1]["content"][0]["text"] == '{"q"'


def test_anthropic_stream_yields_text_and_usage_deltas():
    chunks = [
        {"type": "content_block_delta", "index": 0,
         "delta": {"type": "text_delta", "text": "hello"}},
        {"type": "message_delta", "usage": {"output_tokens": 4}}
    ]
    events = list(from_stream("anthropic", chunks))
    assert events[0]["content"][0]["text"] == "hello"
    assert events[1]["type"] == "usage"


def test_google_stream_yields_incremental_text():
    events = list(from_stream("google", [
        {"candidates": [{"content": {"parts": [{"text": "part"}]}}]}
    ]))
    assert events[0]["channel"] == "delta"
    assert events[0]["content"][0]["text"] == "part"


def test_canonical_events_encode_to_sse_and_decode():
    source = [{"type": "message", "actor": {"type": "assistant"},
               "content": [{"type": "text", "text": "hello"}]}]
    frames = list(to_stream("openai", source))
    restored = list(from_stream("openai", frames))
    assert restored[0]["content"][0]["text"] == "hello"
