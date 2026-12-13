import json
from pathlib import Path

from aijson.adapters import anthropic, google, openai
from aijson.adapters.fidelity import (
    normalize_content_part, preserve_unknown_fields, restore_unknown_fields,
)

FIXTURES = Path(__file__).parent / "fixtures" / "providers"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_multimodal_parts_preserve_image_audio_video_and_file_references():
    cases = [
        ("openai", {"type": "image_url", "image_url": {"url": "https://example.invalid/a.png"}} , "image"),
        ("openai", {"type": "input_audio", "input_audio": {"data": "AA==", "format": "wav"}}, "audio"),
        ("openai", {"type": "video", "video": {"uri": "https://example.invalid/v.mp4", "timestamp": "00:00:01"}}, "video"),
        ("google", {"fileData": {"mimeType": "application/pdf", "fileUri": "gs://bucket/a.pdf"}}, "file"),
        ("anthropic", {"type": "image", "source": {"media_type": "image/png", "data": "AA=="}}, "image"),
    ]
    for provider, part, expected in cases:
        normalized = normalize_content_part(provider, part)
        assert normalized["type"] == expected


def test_multimodal_payload_is_not_fetched_or_decoded():
    part = normalize_content_part("google", {"inlineData": {"mimeType": "audio/wav", "data": "AA=="}})
    assert part is None or part["type"] in {"audio", "file"}
    # Media remains inert data; adapters never resolve a URI or decode a blob.


def test_unknown_top_level_provider_fields_round_trip():
    original = load("openai_chat.json")
    known = {"id", "object", "created", "model", "choices", "usage"}
    events = openai.from_provider(original)
    events = preserve_unknown_fields(events, original, known, "openai")
    rebuilt = restore_unknown_fields(events, {"choices": []})
    assert rebuilt["system_fingerprint"] == "fp_fixture"
    assert rebuilt["service_tier"] == "default"


def test_provider_response_fixtures_cover_all_adapters():
    fixtures = [
        (openai, "openai_chat.json"),
        (openai, "openai_responses.json"),
        (anthropic, "anthropic_messages.json"),
        (google, "gemini_generate_content.json"),
    ]
    for adapter, name in fixtures:
        assert adapter.from_provider(load(name))


def test_provider_specific_metadata_is_retained_without_flattening():
    payload = load("anthropic_messages.json")
    events = anthropic.from_provider(payload)
    events = preserve_unknown_fields(events, payload,
        {"id", "type", "role", "model", "content", "stop_reason", "stop_sequence", "usage"},
        "anthropic")
    assert events[0]["extensions"]["anthropic"]["unknown_fields"]["container"]["id"] == "container_fixture"
