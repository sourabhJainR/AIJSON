import json
from pathlib import Path

from aijson.adapters import anthropic, google, openai
from aijson.adapters.fidelity import normalize_content_part, preserve_unknown_fields, restore_unknown_fields

FIXTURES = Path(__file__).parent / "fixtures" / "providers"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_multimodal_parts_preserve_image_audio_video_and_file_references():
    cases = [
        ("openai", {"type": "image_url", "image_url": {"url": "https://example.invalid/a.png"}}, "image"),
        ("openai", {"type": "input_audio", "input_audio": {"data": "AA==", "format": "wav"}}, "audio"),
        ("openai", {"type": "video", "video": {"uri": "https://example.invalid/v.mp4", "timestamp": "00:00:01"}}, "video"),
        ("google", {"fileData": {"mimeType": "application/pdf", "fileUri": "gs://bucket/a.pdf"}}, "file"),
        ("anthropic", {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AA=="}}, "image"),
        ("google", {"inlineData": {"mimeType": "audio/wav", "data": "AA=="}}, "audio"),
    ]
    for provider, part, expected in cases:
        normalized = normalize_content_part(provider, part)
        assert normalized["type"] == expected
        assert normalized["extensions"][provider]["raw_part"] == part


def test_multimodal_payload_is_inert_and_keeps_media_reference():
    source = {"fileData": {"mimeType": "application/pdf", "fileUri": "gs://bucket/doc.pdf",
                           "displayName": "report.pdf"}}
    part = normalize_content_part("google", source)
    assert part["type"] == "file"
    assert part["mime_type"] == "application/pdf"
    assert part["uri"] == "gs://bucket/doc.pdf"
    assert part["extensions"]["google"]["raw_part"]["fileData"]["displayName"] == "report.pdf"


def test_unknown_top_level_provider_fields_round_trip():
    original = load("openai_chat.json")
    events = openai.from_provider(original)
    rebuilt = openai.to_provider(events)
    assert rebuilt["service_tier"] == "default"


def test_unknown_provider_fields_can_be_restored_without_adapter_context():
    original = load("openai_chat.json")
    events = preserve_unknown_fields(openai.from_provider(original), original,
        {"id", "object", "created", "model", "choices", "usage"}, "openai")
    rebuilt = restore_unknown_fields(events, {"choices": []})
    assert rebuilt["service_tier"] == "default"


def test_provider_response_fixtures_cover_documented_api_shapes():
    fixtures = [
        (openai, "openai_chat.json"),
        (openai, "openai_responses.json"),
        (anthropic, "anthropic_messages.json"),
        (google, "gemini_generate_content.json"),
    ]
    for adapter, name in fixtures:
        events = adapter.from_provider(load(name))
        assert events
        assert any(event.get("type") == "message" for event in events)


def test_anthropic_unknown_root_metadata_survives():
    payload = load("anthropic_messages.json")
    events = anthropic.from_provider(payload)
    assert events[0]["extensions"]["anthropic"]["unknown_fields"]["container"]["id"] == "container_011CpZohnwH4vuy7gazohgSP"
    rebuilt = anthropic.to_provider(events)
    assert rebuilt["container"] == payload["container"]


def test_openai_multimodal_content_round_trips_provider_block():
    block = {"type": "image_url", "image_url": {
        "url": "https://example.invalid/image.png", "detail": "high"}}
    payload = {"choices": [{"message": {"role": "user", "content": [
        {"type": "text", "text": "Describe this image."}, block]}}]}
    events = openai.from_provider(payload)
    rebuilt = openai.to_provider(events)
    assert rebuilt["messages"][0]["content"][1] == block


def test_anthropic_image_content_round_trips_provider_block():
    block = {"type": "image", "source": {
        "type": "base64", "media_type": "image/png", "data": "AA=="}}
    events = anthropic.from_provider({"role": "user", "content": [block]})
    rebuilt = anthropic.to_provider(events)
    assert rebuilt["content"][0] == block


def test_google_audio_and_file_content_round_trip_provider_blocks():
    blocks = [
        {"inlineData": {"mimeType": "audio/wav", "data": "AA=="}},
        {"fileData": {"mimeType": "application/pdf", "fileUri": "gs://bucket/doc.pdf"}}
    ]
    events = google.from_provider({"candidates": [{"content": {
        "role": "model", "parts": blocks}}]})
    rebuilt = google.to_provider(events)
    assert rebuilt["contents"][0]["parts"] == blocks
