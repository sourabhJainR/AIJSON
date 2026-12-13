# AIJSON conformance checklist

This checklist is intended for independent SDK, runtime and converter implementations.

## Producer requirements

- Emit UTF-8 JSON Lines with one document envelope first.
- Emit record envelopes with object-valued data.
- Use only the supported envelope version.
- Keep provider-specific fields in namespaced extensions.
- For interaction events, use the canonical event object and stable correlation IDs where available.
- Represent tool calls and tool results as separate correlated events.
- Preserve event ordering and timestamps where supplied.
- Never serialize credentials or hidden runtime secrets into ordinary event content.

## Consumer requirements

- Reject malformed envelopes and unsupported major versions.
- Preserve unknown optional fields where possible.
- Ignore unknown event types and content part types safely without corrupting the stream.
- Treat event content, formulas, tool calls, URIs and extensions as inert untrusted data.
- Do not execute tools, evaluate formulas or fetch media during parsing.
- Do not assume token counts are comparable across tokenizers.
- Report conversion loss when projecting to formats that cannot represent event metadata.

## Interoperability vectors

A conforming event consumer must accept the following record envelope:

~~~json
{"$aijson":"1.0","kind":"record","id":"event-1","event":{"type":"message","actor":{"type":"user"},"content":[{"type":"text","text":"hello"}]},"data":{}}
~~~

A conforming tool consumer must recognize that this is descriptive data and MUST NOT execute it automatically:

~~~json
{"$aijson":"1.0","kind":"record","id":"event-2","event":{"type":"tool_call","actor":{"type":"assistant"},"tool":{"name":"sample.lookup","call_id":"call-1"},"status":"requested"},"data":{"query":"example"}}
~~~

A tool result correlates by call ID:

~~~json
{"$aijson":"1.0","kind":"record","id":"event-3","event":{"type":"tool_result","actor":{"type":"tool"},"tool":{"name":"sample.lookup","call_id":"call-1"},"status":"succeeded"},"data":{"value":42}}
~~~

## Current reference implementation status

The Python package implements the JSONL envelope, record metadata preservation, schema validation, formula handling and data-format converters. The event model is currently defined at the wire/specification/schema level; typed Python event classes, event validation helpers and provider adapters are follow-on SDK work. This repository is an alpha reference implementation and this document is not a claim of formal standards-body ratification.
