"""Multimodal normalization and loss-aware provider metadata preservation."""
from __future__ import annotations

from copy import deepcopy
from typing import Any


def normalize_content_part(provider: str, part: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize common text/image/audio/video/file blocks without fetching media."""
    p = provider.lower()
    if "text" in part and isinstance(part["text"], str):
        kind = "text"
        result = {"type": kind, "text": part["text"]}
    elif part.get("type") in {"text", "input_text", "output_text"}:
        result = {"type": "text", "text": part.get("text", "")}
    elif "image_url" in part or part.get("type") in {"image", "input_image"}:
        image = part.get("image_url", part.get("source", part))
        uri = image.get("url") if isinstance(image, dict) else None
        data = image.get("data") if isinstance(image, dict) else None
        result = {"type": "image", **({"uri": uri} if uri else {}),
                  **({"data": data} if data else {})}
        mime = image.get("media_type", image.get("mime_type")) if isinstance(image, dict) else None
        if mime:
            result["mime_type"] = mime
    elif "input_audio" in part or part.get("type") in {"input_audio", "audio", "output_audio"}:
        audio = part.get("input_audio", part.get("audio", part))
        result = {"type": "audio"}
        if isinstance(audio, dict):
            for key in ("data", "uri", "format", "mime_type", "transcript"):
                if key in audio:
                    result[{"format": "encoding"}.get(key, key)] = audio[key]
    elif "video" in part or part.get("type") in {"video", "video_frame"}:
        video = part.get("video", part)
        result = {"type": "video"}
        if isinstance(video, dict):
            for key in ("uri", "timestamp", "data", "mime_type"):
                if key in video:
                    result[key] = video[key]
    elif "file_data" in part or "fileData" in part or part.get("type") == "file":
        file_value = part.get("file_data", part.get("fileData", part))
        result = {"type": "file"}
        if isinstance(file_value, dict):
            for key in ("uri", "file_uri", "mime_type", "mimeType", "name", "data"):
                if key in file_value:
                    result[{"file_uri": "uri", "mimeType": "mime_type"}.get(key, key)] = file_value[key]
    else:
        return None
    known = {"type", "text", "image_url", "source", "data", "uri", "mime_type",
             "media_type", "input_audio", "audio", "format", "transcript", "video",
             "timestamp", "file_data", "fileData", "file_uri", "mimeType", "name"}
    unknown = {k: deepcopy(v) for k, v in part.items() if k not in known}
    if unknown:
        result["extensions"] = {p: unknown}
    return result


def preserve_unknown_fields(events: list[dict[str, Any]], payload: dict[str, Any],
                            known_fields: set[str], provider: str) -> list[dict[str, Any]]:
    """Attach unknown top-level response fields to every derived event for round trips."""
    unknown = {k: deepcopy(v) for k, v in payload.items() if k not in known_fields}
    if unknown:
        for event in events:
            event.setdefault("extensions", {}).setdefault(provider, {})["unknown_fields"] = unknown
    return events


def restore_unknown_fields(events: list[dict[str, Any]], payload: dict[str, Any]) -> dict[str, Any]:
    """Restore preserved unknown top-level fields when projecting events back."""
    result = deepcopy(payload)
    for event in events:
        extensions = event.get("extensions") or {}
        for provider_data in extensions.values():
            if isinstance(provider_data, dict):
                result.update(deepcopy(provider_data.get("unknown_fields") or {}))
    return result
