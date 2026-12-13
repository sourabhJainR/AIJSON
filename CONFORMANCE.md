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

## Shared vectors
Run `conformance/vectors/events.json`. The `valid` property is normative. Vectors cover messages, tool lifecycle events and malformed values. SDKs MUST remain forward-compatible with unknown event types and extension keys.

## Provider adapter contract
Adapters consume and return provider-native JSON payloads without requiring vendor SDKs. Conversion must preserve canonical meaning where representable. Provider-only fields belong under `extensions`; unsupported constructs must be surfaced as loss rather than silently misrepresented. Adapters never execute tool calls.

## Reference SDKs
- Python: `src/aijson`
- TypeScript: `sdks/typescript`
- Rust: `sdks/rust`

AIJSON is an alpha reference implementation, not a claim of formal standards-body ratification.
