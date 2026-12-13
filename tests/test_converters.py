import io
import pytest

from aijson import from_csv, from_json, from_xml, to_csv, to_json, to_xml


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
