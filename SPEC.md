# AIJSON 1.0 interoperability specification

Status: public reference specification. Media type: application/vnd.aijson+jsonl. Recommended extension: .aijson. Encoding: UTF-8. Framing: one JSON object followed by LF per envelope.

AIJSON is a provider-neutral interchange format for structured data and AI interaction events. It defines a portable wire format and shared semantics; it does not require a particular model provider, agent framework, tool runtime, transport, tokenizer, or programming language.

## 1. Design principles

1. Provider neutrality: wire data MUST NOT require provider-specific message, tool, model, or response types. Provider-specific details MAY be carried in namespaced extension fields.
2. Data before execution: parsing, validation and conversion MUST NOT execute tools, formulas, instructions, URLs, or embedded code.
3. Loss-aware interoperability: implementations MUST preserve unknown fields where possible and MUST disclose lossy projections.
4. Streaming: each envelope is one independently parseable JSON object. Producers SHOULD emit records incrementally.
5. Stable identity and lineage: events SHOULD have stable event IDs and SHOULD identify conversation, turn and parent relationships where applicable.
6. Extensibility: new event types, modalities and namespaced fields MUST be ignorable by consumers that do not understand them.

## 2. Stream grammar

A stream MUST begin with exactly one document envelope. It MAY contain zero or more record envelopes and MAY end with one footer envelope. Blank lines are ignored by the reference parser. Each non-blank line MUST independently parse as a JSON object.

Document envelope:
- Required: $aijson = "1.0", kind = "document".
- Optional: id (string), schema (JSON Schema object), context (object).
- Other members are preserved as document metadata.

Record envelope:
- Required: $aijson = "1.0", kind = "record", data (object).
- Optional: id (string), context (object), event (AIJSON interaction event object).
- Other members are preserved as record metadata.

Footer envelope:
- Required: $aijson = "1.0", kind = "footer".
- Optional: count (non-negative integer), checksum (implementation-defined string).

## 3. Structured data model

Record data is a JSON object. JSON null, boolean, number, string, array and object retain their JSON meaning. Interoperability profiles MAY define typed wrappers for dates, decimals, binary values, geographic values and references. Typed wrappers MUST be documented by a profile and MUST NOT silently change the meaning of ordinary JSON objects.

The document schema uses JSON Schema Draft 2020-12. A producer SHOULD set additionalProperties according to its compatibility needs. Validators SHOULD report schema errors with record identifiers and line numbers.

## 4. Provider-neutral AI interaction event model

AI interaction events are carried in the optional record-envelope event member. This keeps the event contract separate from business payload data and avoids treating provider message formats as canonical. Event records still carry data; event content or payload MAY reference or duplicate that data according to the application profile.

### 4.1 Canonical fields

- type (required string): message, tool_call, tool_result, handoff, observation, error, usage, state, or a namespaced event type.
- id (recommended string): stable event identifier. If omitted, the record envelope id SHOULD identify the event.
- timestamp (recommended string): RFC 3339 timestamp with timezone.
- actor (recommended object): type and optional id/name. Common types: user, assistant, tool, system, developer, service.
- conversation_id, turn_id (recommended strings): conversation/session and logical turn identity.
- parent_event_id (recommended string): causal parent event.
- sequence (optional non-negative integer): ordering hint within a conversation or stream.
- channel (optional string): input, output, analysis, commentary, final, notification, audit, or a namespaced value.
- content (optional array): ordered content parts.
- tool (optional object): tool identity and invocation correlation.
- status (optional string): requested, running, succeeded, failed, cancelled, or a namespaced lifecycle state.
- usage (optional object): provider-neutral resource accounting.
- extensions (optional object): namespaced provider or implementation metadata.

### 4.2 Content parts and modalities

Content is an ordered array. Each part MUST include type. Standard part types are:
- text: text string.
- json: structured value.
- image, audio, video, file: optional uri, mime_type, name, encoding, data or provider-neutral metadata.
- refusal: textual refusal content.
- untrusted_text: text explicitly marked as untrusted input.

Binary media SHOULD be referenced by URI with media type, size and integrity metadata rather than embedded as base64 in large event streams. Consumers MUST NOT fetch a URI automatically. Media references are inert data.

### 4.3 Tool lifecycle and correlation

A tool invocation MUST be represented as a tool_call event and its completion as a separate tool_result event. Both SHOULD carry tool.call_id; the result MUST correlate to the call ID. Tool metadata SHOULD include a stable name and MAY include a namespaced provider or namespace.

A tool call describes requested work; it is not authorization to execute it. A host MUST apply its own authentication, authorization, approval, validation, timeout and sandbox policies before dispatch. Tool results SHOULD identify success or failure and SHOULD preserve structured output separately from display text.

### 4.4 Handoff, errors, state and usage

- handoff records a transfer of control. Use to for the intended recipient and reason for a short explanation.
- error records a normalized code, message and optional retryable flag. Sensitive stack traces SHOULD remain in protected diagnostics.
- state records a workflow or agent state transition using a namespaced state vocabulary.
- usage records resource accounting. Optional counters include input_tokens, output_tokens, total_tokens, cached_input_tokens, reasoning_tokens, cost, currency, duration_ms and provider_reported. Token counts are estimates unless source and tokenizer are identified. Consumers MUST NOT compare counts from different tokenizers as if identical.

### 4.5 Provider extensions

Provider-specific information MUST be isolated under extensions and SHOULD be namespaced, for example com.example.provider. Producers SHOULD populate canonical fields so consumers can operate without understanding the extension. Extensions MUST NOT redefine standard-field meanings.

## 5. Context, provenance and trust

Envelope context is descriptive metadata, not executable instructions. Producers SHOULD use stable namespaced keys for source, timestamp, locale, units, provenance, tenant and policy references. Consumers MUST treat context, content, tool arguments, external references and extension data as untrusted input.

## 6. Formula profile

Formula values use the exact object form {"$formula":"expression"}. Formula expressions are inert data until a host explicitly evaluates them. Implementations MUST NOT evaluate formulas while parsing, validating or converting unless explicitly requested. Evaluation MUST reject arbitrary code execution, file/network access and unbounded resource use.

## 7. Streaming, ordering and integrity

Implementations SHOULD process one envelope at a time and SHOULD impose configurable limits on line size, nesting depth, record count and formula complexity. Sequence numbers are advisory ordering hints; stream order remains authoritative unless an application profile defines otherwise. A footer count, when present, SHOULD match the number of records.

## 8. Conversion behavior

Converters MUST document lossy mappings. CSV/XLSX are tabular and cannot represent arbitrary nested structures without an encoding convention. XML attributes and mixed content require mapping policy. Spreadsheet formulas MUST NOT be recalculated. Unknown fields and source metadata SHOULD be preserved where feasible. Conversion to plain JSON/TOON/CSV MAY project away envelope metadata and MUST document that loss.

## 9. TOON interoperability

The Python adapter supports TOON through the optional toon-format dependency. TOON is a compact encoding of the JSON data model, not an AIJSON envelope encoding. A plain TOON export encodes record data and does not preserve event envelopes, IDs, context or schema. It MUST NOT execute formula objects. Consumers SHOULD measure actual target-model token counts; TOON is not guaranteed to be smaller for every shape.

## 10. Versioning and conformance

The $aijson value identifies the wire-format version. Additive optional fields and namespaced event/content types are backward-compatible. Changes that alter the meaning or required structure of existing fields require a new incompatible version. Consumers MUST ignore unknown optional fields and MUST reject unsupported major versions. See CONFORMANCE.md for requirements.

## 11 Canonical event-first architecture

AIJSON implementations SHOULD treat the interaction event model as the primary application interchange contract. Structured business data remains supported as event payloads and as standalone records; converters are projections and import/export tools, not competing canonical models. An interaction stream is a sequence of records whose `event` member carries the canonical event. The `data` member carries application payload and MUST NOT be treated as executable instructions.

SDKs MUST expose typed event construction and validation. Provider adapters MUST translate both directions between provider-native payloads and canonical events where the source/target concepts are representable. Lossy fields MUST be retained in namespaced extensions or reported. Provider adapters MUST NOT call provider APIs, dispatch tools or execute content; they are pure data transformations.

The Python reference SDK exposes `AIEvent`, `Actor`, `ContentPart`, `Tool`, `validate_event` and `validate_events`. Provider-neutral JSON adapters are provided for OpenAI Chat Completions/Responses-shaped payloads, Anthropic Messages-shaped payloads and Google Gemini generateContent-shaped payloads. TypeScript and Rust reference SDKs implement event validation and AIJSON event-stream serialization. Shared test vectors are published under `conformance/vectors`.


## 12 Spreadsheet layout profile (additive 1.0 profile)

XLSX imports MAY attach a sparse `metadata.spreadsheet` object to the document. It is a workbook projection, not a repeated property on every row or cell. The profile records worksheet identity, header coordinates, and only non-default presentation properties. Empty `rows`, `columns`, `merged`, `freeze`, `gridlines`, and `zoom` properties MUST be omitted. Default visibility and dimensions MUST NOT be serialized.

Row and column maps are keyed by original Excel coordinates. A row or column entry contains only non-default properties such as `hidden`, `height`/`width`, `outline`, and `collapsed`. Hidden state is presentation metadata: hidden cells remain in the data model and MUST remain available to AI/data consumers. Renderers in faithful mode MUST respect hidden state; data-oriented renderers MAY expose hidden cells without mutating source layout.

Formula cells MAY be represented in record data as the inert object `{"$formula":"=A1+B1"}`. The formula expression MUST be preserved verbatim and MUST NOT be recalculated during import/export. The optional `formulas` map is keyed by cell address. The optional `dependencies` map records direct A1-style cell references for indexing, impact analysis and prompt construction. It is a derived index, not a replacement for the formula expression; consumers MUST retain the original formula and MUST treat dependency extraction as best-effort for advanced Excel syntax.

The profile MAY preserve merged ranges, freeze panes, gridline visibility, zoom and worksheet visibility. Unsupported workbook features MUST NOT be silently represented as preserved. Implementations SHOULD expose an explicit loss report when exporting features they cannot retain.

Token cost SHOULD be measured on the compact serialized layout actually sent to a model. The Python helper `estimate_layout_tokens` uses the requested model tokenizer when the optional `tokenizer` dependency is installed; otherwise it returns a clearly labelled byte-based estimate. Token counts are model/tokenizer-specific and MUST NOT be treated as universal.


## 13 AI workbook context profile

The workbook context profile is a read-only projection of a canonical workbook for model prompts, agents and renderers. It MUST NOT replace or mutate the source workbook. The profile uses compact cell members: `a` (A1 address), `v` (typed value), `f` (formula source), `r` (cached result), `d` (direct dependencies), `s` (style reference), `h` (hyperlink) and `c` (comment). Implementations MUST omit absent members and MUST NOT repeat sheet-level layout on every cell.

The default visibility policy MUST retain hidden row and column data for analytical use and describe hidden coordinates once in sheet layout metadata. A visual-only projection MAY omit hidden cells, but MUST identify that policy in its result. The projection SHOULD support sheet and range selection, deterministic cell ordering and an explicit token budget. Token counts MUST be measured on the exact serialized projection with a named tokenizer where available; estimates MUST be labelled and MUST NOT be presented as exact.

Formula dependency indexes MUST retain original formula expressions. Direct dependencies SHOULD be fully qualified by worksheet. Range expansion MUST be bounded; large ranges SHOULD remain compact range references. Implementations SHOULD report cycles and unresolved or unexpanded ranges. Dependency extraction is advisory and MUST NOT evaluate formulas.


## 14 Workbook patch protocol

A `workbook_patch` contains SHA-256 base and target digests plus deterministic operations for sheet, cell, sheet-property and workbook-metadata changes. Consumers MUST verify the base digest and each operation precondition before applying. Application MUST be atomic from the caller's perspective and MUST NOT mutate the source workbook. Consumers SHOULD verify the target digest. Patches are inert data and MUST NOT execute formulas or external references.

## 15 Formula intelligence

Formula source remains canonical and inert. Implementations MAY expose lexical tokens, function inventories, volatile-function warnings, named-range recognition and supported A1 target resolution, external/structured-reference flags, copy/fill translation, transitive dependency impact and dependency-ordered incremental recalculation plans. Translation MUST preserve absolute row/column markers and MUST NOT alter string literals. Lexical analysis is advisory, not a complete Excel grammar or calculation engine.

## 16 Interchange and benchmark protocol

ODS and Google Sheets adapters MUST return conversion reports and disclose unsupported features. Google Sheets resource mapping MUST NOT imply authentication or remote writes. Benchmarks MUST identify fixture dimensions, tokenizer, bytes, measured tokens, latency and fidelity. Token counts from different tokenizers MUST NOT be compared as equivalent. Serialization efficiency and model-task accuracy MUST be reported separately.
