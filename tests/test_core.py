import io
import pytest

from aijson import Document, Record, dumps, loads, iter_records
from aijson.codec import AIJSONDecodeError
from aijson.formula import FormulaError, evaluate, evaluate_fields


def test_round_trip_preserves_document_and_record_metadata():
    document = Document([Record({"x": 2}, id="r1", context={"source": "test"})],
                        id="doc", schema={"type": "object"}, metadata={"custom": "ok"})
    decoded = loads(dumps(document))
    assert decoded.id == "doc"
    assert decoded.records[0].data == {"x": 2}
    assert decoded.records[0].context == {"source": "test"}
    assert decoded.metadata["custom"] == "ok"


def test_stream_iteration():
    text = dumps(Document([Record({"a": 1}), Record({"a": 2})]))
    assert [r.data["a"] for r in iter_records(io.StringIO(text))] == [1, 2]


def test_rejects_bad_envelope():
    with pytest.raises(AIJSONDecodeError):
        loads('{"kind":"record"}\n')


def test_formula_math_and_dependency_order():
    assert evaluate("quantity * unit_price + 1", {"quantity": 3, "unit_price": 2}) == 7
    assert evaluate_fields({"a": 2, "b": {"$formula": "a * 3"},
                            "c": {"$formula": "b + 1"}})["c"] == 7


def test_formula_rejects_code_execution():
    with pytest.raises(FormulaError):
        evaluate("__import__('os').system('echo unsafe')", {})
    with pytest.raises(FormulaError):
        evaluate("x.__class__", {"x": 1})


def test_formula_rejects_unknown_and_cycles():
    with pytest.raises(FormulaError):
        evaluate_fields({"a": {"$formula": "b + 1"}, "b": {"$formula": "a + 1"}})


def test_csv_round_trip():
    from aijson import from_csv, to_csv
    document = from_csv(io.StringIO("name,qty\nPen,2\n"))
    assert document.records[0].data == {"name": "Pen", "qty": 2}
    exported = to_csv(document)
    assert "Pen" in exported


def test_json_conversion():
    from aijson import from_json, to_json
    document = from_json('[{"name":"Ada","active":true}]')
    assert document.records[0].data["active"] is True
    assert '"Ada"' in to_json(document)


def test_xml_rejects_entities():
    from aijson import from_xml
    with pytest.raises(ValueError):
        from_xml('<!DOCTYPE x [<!ENTITY e "bad">]><x>&e;</x>')


def test_provider_neutral_event_envelope_round_trip():
    event = {
        "type": "tool_call",
        "id": "evt-2",
        "actor": {"type": "assistant"},
        "conversation_id": "conv-1",
        "turn_id": "turn-1",
        "parent_event_id": "evt-1",
        "tool": {"name": "catalog.search", "call_id": "call-1"},
        "status": "requested",
    }
    import json
    source = (
        '{"$aijson":"1.0","kind":"document","id":"conv-1"}' + chr(10)
        + json.dumps({
            "$aijson": "1.0", "kind": "record", "id": "evt-2",
            "event": event, "data": {"query": "AIJSON"}
        }) + chr(10)
    )
    decoded = loads(source)
    assert decoded.records[0].metadata["event"] == event
    assert loads(dumps(decoded)).records[0].metadata["event"] == event


def test_event_schema_accepts_canonical_message():
    import json
    from pathlib import Path
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(Path("schema/aijson-event-1.0.schema.json").read_text())
    event = {
        "type": "message",
        "actor": {"type": "user"},
        "content": [{"type": "text", "text": "hello"}],
    }
    jsonschema.Draft202012Validator(schema).validate(event)
