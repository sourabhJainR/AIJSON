import io
import pytest

from aijson import from_csv, from_json, from_xml, to_xml


def test_csv_preserves_nested_json_cells():
    doc = from_csv(io.StringIO('payload\n"{""a"":1}"\n'))
    assert doc.records[0].data["payload"] == {"a": 1}


def test_json_source_text_does_not_get_treated_as_a_path():
    doc = from_json('{"key":"value"}')
    assert doc.records[0].data == {"key": "value"}


def test_xml_roundtrip_basic():
    doc = from_xml("<items><item><name>Ada</name><age>37</age></item></items>")
    assert doc.records[0].data["name"] == "Ada"
    assert "<name>Ada</name>" in to_xml(doc)


def test_xml_rejects_dtd():
    with pytest.raises(ValueError):
        from_xml('<!DOCTYPE root><root/>')


def test_ndjson_round_trip():
    from aijson import from_ndjson, to_ndjson
    document = from_ndjson(io.StringIO('{"x":1}' + chr(10) + '{"x":2}' + chr(10)))
    assert [row.data["x"] for row in document.records] == [1, 2]
    assert to_ndjson(document).count(chr(10)) == 2


def test_toon_round_trip_and_tab_delimiter():
    toon_format = pytest.importorskip("toon_format")
    from aijson import Document, Record, from_toon, to_toon
    document = Document(records=[
        Record({"id": 1, "name": "Ada"}),
        Record({"id": 2, "name": "Bob"}),
    ])
    encoded = to_toon(document)
    assert "users" not in encoded
    restored = from_toon(encoded)
    assert [record.data for record in restored.records] == [record.data for record in document.records]
    compact = to_toon(document, delimiter="\t")
    assert "\t" in compact
    assert toon_format.loads(compact) == [record.data for record in document.records]


def test_compact_json_conversion_omits_pretty_whitespace():
    from aijson import Document, Record, convert
    document = Document(records=[Record({"name": "Ada"})])
    from aijson.converters import to_json
    assert to_json(document, indent=None) == '[{"name":"Ada"}]'
