# AIJSON

AIJSON is an AI-native, streaming-first data interchange format. It combines the portability of JSON, the record-oriented simplicity of NDJSON, typed values, explicit context, and deterministic formulas.

## Design goals

- Deterministic parsing and serialization; no model or network dependency.
- One UTF-8 JSON object per line (JSONL framing) for streaming and append-friendly storage.
- Explicit document, schema, record, context, and formula conventions.
- Safe formula evaluation through a restricted expression AST; never Python `eval`.
- Loss-aware import/export adapters for CSV, JSON, XML, and XLSX.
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

Install conversion extras as needed:

```bash
pip install 'aijson[xlsx,xml,yaml]'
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
- `from_csv`, `to_csv`, `from_json`, `to_json`, `from_xml`, `to_xml`, `from_xlsx`, `to_xlsx`, `from_yaml`, `to_yaml`, `from_ndjson`, `to_ndjson`: format adapters. YAML requires the optional PyYAML extra.
- `convert`: convenience conversion dispatcher.

## Conversion notes

CSV and XLSX are tabular; nested values are JSON-encoded in cells and formulas are preserved as AIJSON formula objects only when explicitly represented as such. XML attributes and mixed content may not round-trip without a mapping policy. Converters expose explicit options and never silently execute spreadsheet formulas. XLSX support uses `openpyxl`; XML uses the standard library parser and rejects DTD/entity declarations.

## Compatibility and stability

The 1.0 envelope is versioned independently from package releases. Unknown envelope fields are preserved as metadata where possible. Importers should preserve source metadata and report lossy conversions. Formula evaluation is separate from parsing and disabled by default.

## Development

```bash
python -m pip install -e '.[dev,xlsx,xml,yaml]'
pytest
```

Validate and convert from the command line:\n\n```bash\naijson validate data.aijson\naijson convert source.csv --from csv --to aijson -o data.aijson\n```\n\nThe package is not yet published to PyPI; install from GitHub until the first release. See [SPEC.md](SPEC.md), [SECURITY.md](SECURITY.md), and [CONTRIBUTING.md](CONTRIBUTING.md).
