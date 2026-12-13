# AIJSON

AIJSON is an AI-native, streaming-first data interchange format. It combines the portability of JSON, the record-oriented simplicity of NDJSON, typed values, explicit context, and deterministic formulas. It can also convert to and from TOON for compact LLM-facing payloads.

## Design goals

- Deterministic parsing and serialization; no model or network dependency.
- One UTF-8 JSON object per line (JSONL framing) for streaming and append-friendly storage.
- Explicit document, schema, record, context, and formula conventions.
- Safe formula evaluation through a restricted expression AST; never Python `eval`.
- Conversion adapters for CSV, JSON, XML, XLSX, YAML, NDJSON and TOON.
- Optional dependencies are isolated behind clear extras.

## Quick start

```bash
pip install git+https://github.com/sourabhJainR/AIJSON.git
```

```python
from aijson import Document, Record, dumps, loads
from aijson.formula import evaluate

doc = Document(
    schema={"type": "object"},
    records=[
        Record({"item": "Notebook", "quantity": 3, "unit_price": 2.5,
                "total": {"$formula": "quantity * unit_price"}})
    ],
)
text = dumps(doc)
restored = loads(text)
print(evaluate(restored.records[0].data["total"]["$formula"],
               restored.records[0].data))
```

## TOON and compact mode

TOON (Token-Oriented Object Notation) is a compact, lossless encoding of JSON-shaped data. AIJSON uses the official Python implementation instead of maintaining a partial TOON parser.

Install the optional adapter:

```bash
pip install 'aijson[toon]'
```

Python:

```python
from aijson import from_toon, to_toon

compact_text = to_toon(document, delimiter="\t")
restored = from_toon(compact_text)
```

CLI conversions:

```bash
aijson convert source.csv --from csv --to toon --mode compact -o data.toon
aijson convert data.toon --from toon --to aijson -o data.aijson
aijson convert data.toon --from toon --to json --mode compact -o data.json
```

`--mode compact` selects tab-delimited TOON output or minified JSON output. TOON is most effective for arrays of objects with the same fields: the field list is declared once and reused for each row. The TOON encoder's delimiter and indentation options are configurable.

**Important round-trip boundary:** TOON encodes the JSON data model, not the full AIJSON document envelope. The TOON adapter converts each record's `data` object. AIJSON document IDs, record IDs, schema, context, and envelope metadata are not included in a plain TOON export. Use native `.aijson` when those fields must be retained. Formula objects remain ordinary JSON objects in TOON and are never evaluated during conversion.

TOON is not guaranteed to use fewer tokens for every shape. Deeply nested or irregular data may be smaller as compact JSON. Select the output mode based on measured size and tokenizer counts for the target model.

## Install conversion extras

```bash
pip install 'aijson[xlsx,xml,yaml,toon]'
```

## AIJSON wire format

An AIJSON stream consists of newline-delimited JSON envelopes. The first line is a document header; subsequent lines are records. Every line is independently valid JSON.

```jsonl
{"$aijson":"1.0","kind":"document","id":"sales-2026","schema":{"type":"object","properties":{"quantity":{"type":"integer"},"unit_price":{"type":"number"}}}}
{"$aijson":"1.0","kind":"record","id":"row-1","data":{"quantity":3,"unit_price":2.5,"total":{"$formula":"quantity * unit_price"}}}
```

Reserved envelope fields:
- `$aijson`: format version.
- `kind`: `document`, `record`, or `footer`.
- `schema`: optional JSON Schema for record data.
- `context`: optional descriptive, provenance, or task context. It is data, not executable instructions.
- `data`: record payload.
- `$formula`: formula expression object. Formula evaluation is opt-in.

## Formula language

The initial evaluator supports numeric literals, field references, parentheses, arithmetic (`+`, `-`, `*`, `/`, `//`, `%`, `**`), comparisons, boolean operations, conditional expressions, and a small allowlist of functions (`abs`, `min`, `max`, `round`, `sum`). Attribute access, indexing, comprehensions, imports, arbitrary calls, and code execution are rejected. Formula dependencies can be evaluated explicitly with `evaluate_fields`.

## Python API

- `loads` / `dumps`: parse and serialize AIJSON.
- `iter_records` / `write_records`: streaming APIs.
- `validate`: validate record data against JSON Schema (optional `jsonschema` extra).
- `from_csv`, `to_csv`, `from_json`, `to_json`, `from_xml`, `to_xml`, `from_xlsx`, `to_xlsx`, `from_yaml`, `to_yaml`, `from_ndjson`, `to_ndjson`, `from_toon`, `to_toon`: format adapters.
- `convert`: convenience conversion dispatcher; supports `mode="compact"`.

## Conversion notes

CSV and XLSX are tabular; nested values are JSON-encoded in cells and formulas are preserved as AIJSON formula objects only when explicitly represented as such. XML attributes and mixed content may not round-trip without a mapping policy. Spreadsheet formulas are never recalculated by the converter. XLSX support uses `openpyxl`; XML uses the standard library parser and rejects DTD/entity declarations. YAML uses PyYAML safe loading. TOON uses the optional `toon-format` package and preserves JSON values, but a plain TOON export does not retain AIJSON envelope metadata.

## Compatibility and stability

The 1.0 envelope is versioned independently from package releases. Unknown envelope fields are preserved as metadata where possible. Importers should preserve source metadata and report lossy conversions. Formula evaluation is separate from parsing and disabled by default.

## Development

```bash
python -m pip install -e '.[dev,xlsx,xml,yaml,toon]'
pytest
```

The package is not yet published to PyPI; install from GitHub until the first release. See [SPEC.md](SPEC.md), [SECURITY.md](SECURITY.md), and [CONTRIBUTING.md](CONTRIBUTING.md).
