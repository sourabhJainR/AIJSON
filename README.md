# AIJSON

AIJSON is a provider-neutral standard for exchanging structured data and AI interaction events. It defines a versioned streaming JSONL wire format, a canonical event model, schema and formula conventions, and converters for common data formats. It does not require a specific AI provider, model, agent framework, tool runtime, or programming language.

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

## Automatic token-aware format selection

AIJSON can compare compact JSON, tab-delimited TOON, and NDJSON using the tokenizer for the destination model. It selects the candidate with the lowest measured token count; it does not use file size or character count as a proxy.

Install both optional extras:

```bash
pip install 'aijson[toon,tokenizer]'
```

CLI:

```bash
aijson select-format records.aijson --from aijson --model gpt-4o -o records.optimized
```

The selected representation is written to the output file (or stdout). A token-count report for all candidates is printed to stderr. The CLI uses `tiktoken.encoding_for_model`; unsupported model identifiers fail with a clear error instead of falling back to an estimate.

Python:

```python
from aijson import loads, select_format

document = loads(open("records.aijson", encoding="utf-8").read())
selection = select_format(document, target_model="gpt-4o")
print(selection.format, selection.token_count)
print(selection.content)
print(selection.report())
```

For Anthropic, Google, local models, or any tokenizer not mapped by tiktoken, pass a model-specific token counter:

```python
selection = select_format(
    document,
    target_model="provider/model-id",
    tokenizer=lambda text: len(provider_tokenizer.encode(text)),
)
```

The callback must count the exact candidate text with the target model's tokenizer. Provider tokenization APIs can be used where available. This keeps provider-specific tokenizer dependencies outside the AIJSON core.

**Data boundary:** selection compares the record payload representations. As with the existing plain TOON/JSON/NDJSON converters, document IDs, schema, context, record IDs and envelope metadata are not preserved in these exports. Keep native AIJSON when that envelope information is required. The selected format is a transport optimization, not a change to the AIJSON canonical data model.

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


## Provider-neutral AI interaction events

AIJSON uses a canonical event object on the record envelope's optional event property. Business/application values remain in data. The event contract covers messages, tool calls and results, handoffs, observations, errors, state transitions and usage.

~~~jsonl
{"$aijson":"1.0","kind":"document","id":"conversation-42"}
{"$aijson":"1.0","kind":"record","id":"evt-1","event":{"type":"message","actor":{"type":"user","id":"user-7"},"conversation_id":"conversation-42","turn_id":"turn-1","channel":"input","content":[{"type":"text","text":"Find the total for order A-17."}]},"data":{"request_id":"req-1"}}
{"$aijson":"1.0","kind":"record","id":"evt-2","event":{"type":"tool_call","actor":{"type":"assistant"},"conversation_id":"conversation-42","turn_id":"turn-1","parent_event_id":"evt-1","tool":{"name":"orders.get","call_id":"call-9"},"status":"requested"},"data":{"order_id":"A-17"}}
{"$aijson":"1.0","kind":"record","id":"evt-3","event":{"type":"tool_result","actor":{"type":"tool"},"conversation_id":"conversation-42","turn_id":"turn-1","parent_event_id":"evt-2","tool":{"name":"orders.get","call_id":"call-9"},"status":"succeeded"},"data":{"total":7.5}}
~~~

Canonical event fields include type, id, timestamp, actor, conversation_id, turn_id, parent_event_id, sequence, channel, content, tool, status, usage and extensions. Provider-specific metadata belongs under namespaced extensions. Tool calls are inert descriptions, not permission to execute; a runtime must independently authorize and validate dispatch.

The Python codec already preserves unknown record-envelope fields as metadata, so event objects round-trip without requiring a provider SDK. The event JSON Schema is at [schema/aijson-event-1.0.schema.json](schema/aijson-event-1.0.schema.json). See [profiles/ai-interaction-1.0.md](profiles/ai-interaction-1.0.md) and [CONFORMANCE.md](CONFORMANCE.md).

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

## Canonical AI interaction events

AIJSON's primary interchange contract is its provider-neutral event model. Python applications can create, validate, serialize and convert canonical events without depending on a provider SDK:

```python
from aijson import AIEvent, Actor, ContentPart, Tool, validate_events, dumps, Document

events = [
    AIEvent(type="message", actor=Actor("user"),
            content=[ContentPart("text", text="Find recent AI research")]),
    AIEvent(type="tool_call", actor=Actor("assistant"),
            tool=Tool("web.search", call_id="call-1"),
            content=[ContentPart("json", value={"query": "AI research"})]),
]
validate_events(events)
document = Document(records=[event.to_record() for event in events])
wire = dumps(document)
```

### Provider adapters

The `aijson.adapters` package translates plain provider payload dictionaries to and from canonical events. It has no vendor SDK or credential dependency:

```python
from aijson.adapters import openai, anthropic, google

events = openai.from_provider(provider_response)
provider_request = anthropic.to_provider([event.to_dict() for event in events])
gemini_request = google.to_provider([event.to_dict() for event in events])
```

Adapters currently cover common OpenAI Chat Completions and Responses shapes, Anthropic Messages content blocks, and Google Gemini generateContent candidates. They are data converters, not API clients; provider-specific details outside the normalized subset may need explicit extensions.

### SDKs and conformance

- Python SDK: `src/aijson`
- TypeScript SDK: `sdks/typescript`
- Rust SDK: `sdks/rust`
- Shared language-neutral vectors: `conformance/vectors/events.json`
- Cross-language requirements: [CONFORMANCE.md](CONFORMANCE.md)

The event model is the canonical AI application interchange layer. CSV, XML, XLSX, JSON, TOON and NDJSON converters remain available for structured-data import/export; those projections may lose event metadata and must not replace the canonical event stream.
