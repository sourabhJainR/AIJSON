from aijson import Document, Record
from aijson import token_selection


def test_selects_format_by_token_count_not_character_count(monkeypatch):
    document = Document(records=[Record({"name": "Ada", "active": True})])
    monkeypatch.setattr(token_selection, "to_toon", lambda *args, **kwargs: "TOON-CANDIDATE")
    counts = {"json": 90, "toon": 12, "ndjson": 40}

    result = token_selection.select_format(
        document, "provider/model-x",
        tokenizer=lambda text: counts[
            "toon" if text == "TOON-CANDIDATE"
            else "ndjson" if text.endswith("\n")
            else "json"
        ],
    )

    assert result.format == "toon"
    assert result.content == "TOON-CANDIDATE"
    assert result.token_count == 12
    assert {item.format: item.token_count for item in result.candidates} == counts


def test_equal_token_counts_use_deterministic_format_order(monkeypatch):
    document = Document(records=[Record({"x": 1})])
    monkeypatch.setattr(token_selection, "to_toon", lambda *args, **kwargs: "toon")
    result = token_selection.select_format(document, "test-model", tokenizer=lambda _: 5)
    assert result.format == "json"


def test_rejects_invalid_tokenizer_result(monkeypatch):
    document = Document(records=[Record({"x": 1})])
    monkeypatch.setattr(token_selection, "to_toon", lambda *args, **kwargs: "toon")
    import pytest
    with pytest.raises(ValueError, match="non-negative integer"):
        token_selection.select_format(document, "test-model", tokenizer=lambda _: 1.5)


def test_requires_tokenizer_for_unknown_model(monkeypatch):
    import pytest
    monkeypatch.setattr(token_selection, "to_toon", lambda *args, **kwargs: "toon")
    monkeypatch.setattr(token_selection, "_model_token_counter",
                        lambda model: (_ for _ in ()).throw(ValueError("No tokenizer mapping")))
    with pytest.raises(ValueError, match="No tokenizer mapping"):
        token_selection.select_format(Document(), "unknown-provider/model")
