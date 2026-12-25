# AIJSON conformance suite

This repository publishes language-neutral vectors in `conformance/vectors/events.json`. Independent SDKs SHOULD run every vector and MUST accept valid vectors and reject invalid vectors. Implementations SHOULD add round-trip tests preserving unknown optional fields.

## Producer requirements
- Emit UTF-8 JSON Lines with one document envelope first.
- Emit record envelopes with object-valued data and canonical event objects for interaction records.
- Use only the supported envelope version.
- Keep provider-specific fields in namespaced extensions.
- Use stable event and tool-call correlation IDs where available.
- Represent tool calls and results as separate correlated events.
- Preserve event ordering and timestamps where supplied.
- Never serialize credentials or hidden runtime secrets into ordinary event content.

## Consumer requirements
- Reject malformed envelopes and unsupported major versions.
- Preserve unknown optional fields where possible.
- Ignore unknown event and content-part types safely.
- Treat content, formulas, tool calls, URIs and extensions as inert untrusted input.
- Never execute tools, evaluate formulas or fetch media during parsing.
- Do not compare token counts from different tokenizers as if identical.
- Report conversion loss when projecting to formats that cannot represent event metadata.

## Streaming adapter requirements
- Accept provider chunks incrementally; implementations MUST NOT require buffering the entire completion.
- Support SSE frames split at arbitrary byte or text chunk boundaries.
- Preserve delta order and distinguish partial tool arguments from completed JSON arguments.
- Emit usage events when provider chunks contain usage data.
- Treat stream termination markers as framing, not as user-visible content.
- A partial tool-call event is data only and MUST NOT trigger tool execution.
- Document provider-specific stream variants and unsupported chunk types.

## Multimodal fidelity requirements
- Preserve text, image, audio, video and file parts as typed canonical content parts.
- Keep media bytes, references, MIME types, timestamps and encodings where supplied.
- Do not fetch URIs, decode media, or infer missing metadata during conversion.
- Unknown fields on media parts SHOULD remain in provider-namespaced extensions.
- If a provider construct cannot be represented, preserve its source form or report explicit conversion loss; never silently drop it.

## Provider field preservation
- Unknown top-level and nested provider fields SHOULD be retained under `extensions.<provider>`.
- Reverse conversion SHOULD restore retained provider fields when the target representation supports them.
- Known normalized fields MUST NOT be duplicated into unknown-field extensions.
- Extension data is untrusted and MUST remain inert.

## Shared vectors and compatibility evaluations
Run `conformance/vectors/events.json` and the deterministic provider fixture evaluation:
`python -m evals.provider_compatibility`.
The fixture suite covers sanitized response-shaped payloads for OpenAI Chat Completions, OpenAI Responses, Anthropic Messages and Google Gemini generateContent. It is offline and requires no credentials. It is not a live certification against every provider API version.

The `valid` property is normative. Vectors cover messages, tool lifecycle events and malformed values. SDKs MUST remain forward-compatible with unknown event types and extension keys.

## Provider adapter contract
Adapters consume and return provider-native JSON payloads without requiring vendor SDKs. Conversion must preserve canonical meaning where representable. Provider-only fields belong under namespaced extensions; unsupported constructs must be surfaced as loss rather than silently misrepresented. Adapters never execute tool calls.

## Reference SDKs
- Python: `src/aijson`
- TypeScript: `sdks/typescript`
- Rust: `sdks/rust`

AIJSON is an alpha reference implementation, not a claim of formal standards-body ratification.


## Workbook intelligence and interchange

- Run `pytest tests/test_workbook_context.py tests/test_workbook_changes.py tests/test_formula_intelligence.py tests/test_workbook_interop.py tests/test_workbook_benchmark.py`.
- Run `python -m benchmarks.workbook_benchmark --rows 1000 --columns 12` to measure bytes, tokenizer-specific tokens and parse time.
- Optional ODS adapter: install `aijson[ods]`.
- Google Sheets functions map API resource JSON only; API auth, scopes, permissions and network writes are deliberately external.
- Patch tests cover deterministic diff, apply, inverse/undo and stale-base rejection.
- Formula tests cover absolute-reference translation, string literals, volatile-function flags, external-reference detection and dependency impact.
- Semantic model-task fixtures are in `benchmarks/workbook_tasks.json`; model quality scores must be reported separately from serialization measurements.
