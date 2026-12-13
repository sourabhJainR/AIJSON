import json
from pathlib import Path

from aijson.adapters import anthropic, google, openai
from aijson.adapters.fidelity import normalize_content_part, preserve_unknown_fields, restore_unknown_fields
from evals.provider_compatibility import run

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
    assert rebuilt["system_fingerprint"] == "fp_fixture"
    assert rebuilt["service_tier"] == "default"


def test_unknown_provider_fields_can_be_restored_without_adapter_context():
    original = load("openai_chat.json")
    events = preserve_unknown_fields(openai.from_provider(original), original,
        {"id", "object", "created", "model", "choices", "usage"}, "openai")
    rebuilt = restore_unknown_fields(events, {"choices": []})
    assert rebuilt["system_fingerprint"] == "fp_fixture"


def test_provider_response_fixtures_cover_all_adapters_and_multimodal_shapes():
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


def test_anthropic_unknown_nested_and_root_metadata_survives():
    payload = load("anthropic_messages.json")
    events = anthropic.from_provider(payload)
    assert events[0]["extensions"]["anthropic"]["unknown_fields"]["container"]["id"] == "container_fixture"
    image = next(part for part in events[0]["content"] if part["type"] == "image")
    assert image["extensions"]["anthropic"]["raw_part"]["source"]["type"] == "base64"


def test_google_fixture_keeps_audio_and_file_parts():
    events = google.from_provider(load("gemini_generate_content.json"))
    parts = events[0]["content"]
    assert [part["type"] for part in parts] == ["text", "audio", "file"]


def test_provider_compatibility_eval_report_passes():
    report = run()
    assert report["passed"], report
    assert report["fixtures"] == 4
    assert report["types"]["message"] >= 4



def test_reverse_adapters_restore_original_multimodal_provider_blocks():
    openai_payload = load("openai_chat.json")
    openai_result = openai.to_provider(openai.from_provider(openai_payload))
    openai_media = openai_result["messages"][0]["content"][1]
    assert openai_media == openai_payload["choices"][0]["message"]["content"][1]

    anthropic_payload = load("anthropic_messages.json")
    anthropic_result = anthropic.to_provider(anthropic.from_provider(anthropic_payload))
    assert anthropic_result["content"][1] == anthropic_payload["content"][1]

    google_payload = load("gemini_generate_content.json")
    google_result = google.to_provider(google.from_provider(google_payload))
    assert google_result["contents"][0]["parts"][1:] == google_payload["candidates"][0]["content"]["parts"][1:]
