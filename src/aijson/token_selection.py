from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Callable

from .converters import to_json, to_ndjson, to_toon
from .models import Document


TokenCounter = Callable[[str], int]


@dataclass(frozen=True, slots=True)
class FormatCandidate:
    format: str
    token_count: int
    character_count: int


@dataclass(frozen=True, slots=True)
class FormatSelection:
    format: str
    content: str
    token_count: int
    candidates: tuple[FormatCandidate, ...]
    target_model: str

    def report(self) -> dict[str, Any]:
        return {
            "format": self.format,
            "token_count": self.token_count,
            "target_model": self.target_model,
            "candidates": [asdict(candidate) for candidate in self.candidates],
        }


def _model_token_counter(target_model: str) -> TokenCounter:
    try:
        import tiktoken
    except ImportError as exc:
        raise ImportError(
            "Model-aware token counting requires the optional dependency: "
            "pip install 'aijson[tokenizer]'"
        ) from exc
    try:
        encoding = tiktoken.encoding_for_model(target_model)
    except KeyError as exc:
        raise ValueError(
            f"No tokenizer mapping is available for model {target_model!r}. "
            "Pass a tokenizer callable for this model; estimates are not used."
        ) from exc
    return lambda text: len(encoding.encode(text))


def select_format(
    document: Document,
    target_model: str,
    *,
    tokenizer: TokenCounter | None = None,
) -> FormatSelection:
    """Choose the lowest-token JSON, TOON, or NDJSON representation.

    Supply a model-specific tokenizer callable for providers not supported by
    tiktoken. The callable receives the exact candidate text and returns its
    token count. No character/byte-size estimate is used as a fallback.
    """
    if not isinstance(document, Document):
        raise TypeError("document must be an AIJSON Document")
    if not target_model or not target_model.strip():
        raise ValueError("target_model must be a non-empty model identifier")
    count_tokens = tokenizer or _model_token_counter(target_model)

    candidates = [
        ("json", to_json(document, indent=None)),
        ("toon", to_toon(document, delimiter="\t")),
        ("ndjson", to_ndjson(document)),
    ]
    measured = []
    for format_name, content in candidates:
        count = count_tokens(content)
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise ValueError("tokenizer must return a non-negative integer token count")
        measured.append((FormatCandidate(format_name, count, len(content)), content))

    # Stable tie-break order is JSON, TOON, then NDJSON.
    measured.sort(key=lambda item: item[0].token_count)
    winner, content = measured[0]
    return FormatSelection(
        format=winner.format,
        content=content,
        token_count=winner.token_count,
        candidates=tuple(item[0] for item in measured),
        target_model=target_model,
    )
