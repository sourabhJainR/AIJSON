# AI Interaction Profile 1.0

This profile defines a portable representation of model and agent interaction independent of provider SDKs.

## Event envelope

Attach the event object to the record envelope's event property. Keep application/business values in the record's data property. A record can represent a data-only item by omitting event.

## Event types

| Type | Meaning | Minimum recommended fields |
|---|---|---|
| message | User, assistant, system or developer message | actor, content |
| tool_call | Request to invoke a named capability | actor, tool.name, tool.call_id, content or data |
| tool_result | Result of a prior tool call | actor, tool.call_id, status, content or data |
| handoff | Transfer of control to another actor | actor, to, parent_event_id |
| observation | Environment or external observation | actor, content |
| error | Normalized failure | code, message, retryable |
| usage | Resource accounting | usage |
| state | Workflow or agent state transition | actor, status |

Event names are extensible. Namespaced event names are recommended for domain-specific types.

## Correlation and ordering

Use event.id or the record envelope id as the stable event identity. conversation_id groups a session. turn_id groups events belonging to a logical response or task. parent_event_id expresses causality. tool.call_id joins tool_call and tool_result. sequence is an optional monotonic ordering hint. The physical stream order is authoritative unless a higher-level profile says otherwise.

## Actor and channel

Actor.type identifies the kind of participant, not a vendor role enum. Common values are user, assistant, tool, system, developer and service. Channel names describe intent, not vendor-specific API fields. Consumers MUST treat unknown actor and channel values as opaque strings.

## Content

Content is an ordered array. Each part uses a type discriminator. Text and JSON content SHOULD be represented inline. Large binary media SHOULD use a URI, MIME type, byte size and digest in the part metadata. A URI is not a command to fetch. Unknown content part types MUST be preserved or skipped safely without discarding the enclosing event.

## Tool safety

A tool_call is an event describing intent, not an executable instruction. A consumer MUST NOT dispatch a tool call solely because it parsed the event. Execution requires a separate runtime decision and policy checks. Tool results MUST correlate to a call ID and SHOULD identify status.

## Usage

Token counters MUST identify their source/tokenizer when meaningful comparisons are required. A provider-reported count and an estimated count SHOULD be distinguishable. Cost SHOULD include currency. Implementations MUST NOT invent unavailable usage counters.

## Provider-specific metadata

Store vendor-specific request IDs, model names, finish reasons, safety annotations and raw response fragments under a reverse-DNS or otherwise globally unique key in extensions. Canonical fields remain the portable contract.

## Security and privacy

Treat event content, tool arguments, extension fields, context and media references as untrusted. Do not automatically dereference URIs, execute formulas, run tools or expose secrets. Implementations SHOULD define retention, redaction and access-control policies outside the wire format.
