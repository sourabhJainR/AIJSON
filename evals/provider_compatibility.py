"""Deterministic compatibility evaluation over provider-published response fixtures."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from aijson.adapters import anthropic, fidelity, google, openai, streaming

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "providers"


def run() -> dict[str, Any]:
    adapters = {"openai_chat": openai, "openai_responses": openai,
                "anthropic_messages": anthropic, "gemini_generate_content": google}
    report: dict[str, Any] = {
        "fixtures": 0, "events": 0, "types": {}, "multimodal_parts": 0,
        "unknown_field_round_trips": 0, "streaming_cases": 0, "failures": [],
    }
    for path in sorted(FIXTURES.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            adapter = adapters[path.stem]
            events = adapter.from_provider(payload)
            report["fixtures"] += 1
            report["events"] += len(events)
            for event in events:
                report["types"][event["type"]] = report["types"].get(event["type"], 0) + 1
                report["multimodal_parts"] += sum(
                    part.get("type") in {"image", "audio", "video", "file"}
                    for part in event.get("content", [])
                )
            provider_key = path.stem.split("_")[0]
            preserved = {}
            for event in events:
                provider_data = (event.get("extensions") or {}).get(provider_key) or {}
                preserved.update(provider_data.get("unknown_fields") or {})
            if preserved:
                restored = adapter.to_provider(events)
                missing = sorted(key for key in preserved if key not in restored)
                if missing:
                    report["failures"].append({
                        "fixture": path.name, "reason": f"unknown fields not restored: {missing}"
                    })
                else:
                    report["unknown_field_round_trips"] += 1
            if not events:
                report["failures"].append({"fixture": path.name, "reason": "no canonical events"})
        except Exception as exc:
            report["failures"].append({"fixture": path.name, "reason": str(exc)})

    stream_vectors = {
        "openai": [{"choices": [{"delta": {"content": "chunk"}}]}],
        "anthropic": [{"type": "content_block_delta", "index": 0,
                       "delta": {"type": "text_delta", "text": "chunk"}}],
        "google": [{"candidates": [{"content": {"parts": [{"text": "chunk"}]}}]}],
    }
    for provider, chunks in stream_vectors.items():
        events = list(streaming.from_stream(provider, iter(chunks)))
        if any(event.get("type") == "message" for event in events):
            report["streaming_cases"] += 1
        else:
            report["failures"].append({"fixture": f"{provider}-stream", "reason": "no message delta"})

    media_vectors = [
        ("openai", {"type": "image_url", "image_url": {"url": "https://example.invalid/a.png"}}, "image"),
        ("openai", {"type": "input_audio", "input_audio": {"data": "AA==", "format": "wav"}}, "audio"),
        ("anthropic", {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AA=="}}, "image"),
        ("google", {"fileData": {"mimeType": "application/pdf", "fileUri": "gs://bucket/a.pdf"}}, "file"),
    ]
    for provider, source, expected in media_vectors:
        part = fidelity.normalize_content_part(provider, source)
        if part and part.get("type") == expected and part["extensions"][provider]["raw_part"] == source:
            report["multimodal_parts"] += 1
        else:
            report["failures"].append({"fixture": f"{provider}-{expected}", "reason": "multimodal fidelity mismatch"})

    report["passed"] = (
        not report["failures"]
        and report["fixtures"] == len(adapters)
        and report["streaming_cases"] == len(stream_vectors)
        and report["multimodal_parts"] >= len(media_vectors)
        and report["unknown_field_round_trips"] >= 2
    )
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
