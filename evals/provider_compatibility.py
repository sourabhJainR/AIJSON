"""Deterministic compatibility evaluation over sanitized provider response fixtures."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from aijson.adapters import anthropic, google, openai

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "providers"


def run() -> dict[str, Any]:
    adapters = {"openai_chat": openai, "openai_responses": openai,
                "anthropic_messages": anthropic, "gemini_generate_content": google}
    report: dict[str, Any] = {"fixtures": 0, "events": 0, "types": {}, "failures": []}
    for path in sorted(FIXTURES.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            adapter = adapters[path.stem]
            events = adapter.from_provider(payload)
            report["fixtures"] += 1
            report["events"] += len(events)
            for event in events:
                report["types"][event["type"]] = report["types"].get(event["type"], 0) + 1
            if not events:
                report["failures"].append({"fixture": path.name, "reason": "no canonical events"})
        except Exception as exc:  # evaluation report intentionally records fixture failures
            report["failures"].append({"fixture": path.name, "reason": str(exc)})
    report["passed"] = not report["failures"] and report["fixtures"] == len(adapters)
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
