# AIJSON 1.0 wire specification

Status: initial reference specification. Media type: application/vnd.aijson+jsonl. Recommended extension: .aijson. Encoding: UTF-8. Framing: one JSON object followed by LF per envelope.

## 1. Stream grammar

A stream MUST begin with exactly one document envelope. It MAY contain zero or more record envelopes and MAY end with one footer envelope. Blank lines are ignored by the reference parser. Each non-blank line MUST independently parse as a JSON object.

Document envelope:
- Required: $aijson = "1.0", kind = "document".
- Optional: id (string), schema (JSON Schema object), context (object).
- Other members are preserved as document metadata.

Record envelope:
- Required: $aijson = "1.0", kind = "record", data (object).
- Optional: id (string), context (object).
- Other members are preserved as record metadata.

Footer envelope:
- Required: $aijson = "1.0", kind = "footer".
- Optional: count (non-negative integer), checksum (implementation-defined string).

## 2. Data model

Record data is a JSON object. JSON null, boolean, number, string, array and object retain their JSON meaning. Interoperability profiles MAY define typed wrappers for dates, decimals, binary values and references. Reserved wrappers MUST use a collision-safe convention and MUST NOT be confused with ordinary user objects without schema or explicit profile.

Formula values use the exact object form {"$formula":"expression"}. Formula expressions are inert data until a host explicitly evaluates them. Implementations MUST NOT evaluate formulas while parsing, validating or converting unless the caller explicitly requests evaluation.

## 3. Context and provenance

context is descriptive metadata, not executable instructions. Producers SHOULD use stable namespaced keys for agent, task, source, timestamp, locale, units, and provenance. Consumers MUST treat context as untrusted input.

## 4. AI interaction profile

AIJSON does not prescribe a single agent framework. Producers MAY use record envelope metadata to represent interoperable AI events:
- role: system, developer, user, assistant, tool, or a namespaced role.
- channel: analysis, final, commentary, summary, or a namespaced channel.
- event: message, tool_call, tool_result, handoff, observation, or a namespaced event.
- tool_name and tool_call_id: tool invocation identity and correlation.
- conversation_id, turn_id, trace_id and parent_id: event lineage.
- modality: text, image, audio, video, structured, or a namespaced modality.
- usage: provider-neutral token or resource usage metadata.

These fields are conventions, not executable directives. Tool calls MUST be treated as data until an authorized host explicitly dispatches them. Payloads MAY contain references to external binary objects; readers MUST NOT fetch them implicitly.

Example event envelopes:

    {"$aijson":"1.0","kind":"record","event":"message","role":"user","data":{"text":"Summarize this report"}}
    {"$aijson":"1.0","kind":"record","event":"tool_call","role":"assistant","tool_name":"search","tool_call_id":"call-1","data":{"query":"annual report"}}
    {"$aijson":"1.0","kind":"record","event":"tool_result","role":"tool","tool_call_id":"call-1","data":{"items":[]}}

## 5. Schema

schema uses JSON Schema Draft 2020-12. A producer SHOULD set additionalProperties according to its compatibility needs. Validators SHOULD report schema errors with record identifiers and line numbers.

## 5. Formula profile

The reference Python implementation supports numeric and scalar literals, field names, arithmetic, comparisons, boolean operators, conditional expressions and allowlisted pure functions. Implementations MAY support additional functions only when explicitly declared in a profile. Evaluation MUST be deterministic for the same input and profile, and MUST reject arbitrary code execution, file/network access and unbounded resource use.

## 6. Streaming and integrity

Implementations SHOULD process one envelope at a time and SHOULD impose configurable limits on line size, nesting depth, record count and formula complexity. A footer count, when present, SHOULD match the number of records. Checksums MUST identify the algorithm and byte scope in a future profile.

## 7. Conversion behavior

Converters MUST document lossy mappings. CSV/XLSX are tabular and cannot represent arbitrary nested structures without an encoding convention. XML attributes and mixed content require mapping policy. Spreadsheet formulas MUST NOT be recalculated by the converter. Unknown fields and source metadata SHOULD be preserved where feasible.

## 8. Versioning

The envelope version identifies wire compatibility, not the SDK version. A reader MUST reject unsupported major versions. Minor-compatible readers SHOULD preserve unknown fields. Future incompatible changes require a new major wire version.
