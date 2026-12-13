export type Actor = { type: string; id?: string; name?: string };
export type ContentPart = { type: string; text?: string; value?: unknown; uri?: string; mime_type?: string; name?: string; encoding?: string; data?: unknown; [key: string]: unknown };
export type Tool = { name: string; call_id?: string; namespace?: string; provider?: string };
export type AIEvent = {
  type: string; id?: string; timestamp?: string; actor?: Actor;
  conversation_id?: string; turn_id?: string; parent_event_id?: string;
  sequence?: number; channel?: string; content?: ContentPart[];
  tool?: Tool; status?: string; usage?: Record<string, unknown>;
  extensions?: Record<string, unknown>; [key: string]: unknown;
};
export type EventRecord = { $aijson: "1.0"; kind: "record"; id?: string; event: AIEvent; data: Record<string, unknown> };

export function validateEvent(event: AIEvent): void {
  if (!event || typeof event.type !== "string" || !event.type.trim()) throw new Error("event.type must be a non-empty string");
  if (event.sequence !== undefined && (!Number.isInteger(event.sequence) || event.sequence < 0)) throw new Error("event.sequence must be a non-negative integer");
  if (event.timestamp !== undefined && Number.isNaN(Date.parse(event.timestamp))) throw new Error("event.timestamp must be RFC 3339");
  if (event.actor !== undefined && (!event.actor || typeof event.actor.type !== "string")) throw new Error("event.actor.type is required");
  if (event.content !== undefined && (!Array.isArray(event.content) || event.content.some(p => !p || typeof p.type !== "string"))) throw new Error("each content part requires type");
  if (event.type === "tool_call" && !event.tool) throw new Error("tool_call requires tool metadata");
  if (event.type === "tool_result" && !event.tool?.call_id) throw new Error("tool_result requires tool.call_id");
}
export function validateEvents(events: AIEvent[], requireToolPairs = false): void {
  const calls = new Set<string>(), ids = new Set<string>();
  for (const event of events) {
    validateEvent(event);
    if (event.id && ids.has(event.id)) throw new Error(`duplicate event id: ${event.id}`);
    if (event.id) ids.add(event.id);
    const callId = event.tool?.call_id;
    if (event.type === "tool_call" && callId) { if (calls.has(callId)) throw new Error(`duplicate tool call id: ${callId}`); calls.add(callId); }
    if (event.type === "tool_result" && callId && !calls.delete(callId)) throw new Error(`tool result has no preceding call: ${callId}`);
  }
  if (requireToolPairs && calls.size) throw new Error("tool calls missing results");
}
export function eventToRecord(event: AIEvent, data: Record<string, unknown> = {}): EventRecord {
  validateEvent(event);
  return { $aijson: "1.0", kind: "record", ...(event.id ? {id:event.id} : {}), event, data };
}
export function encodeEventStream(events: AIEvent[]): string {
  validateEvents(events);
  return [{ $aijson:"1.0", kind:"document" }, ...events.map(e => eventToRecord(e)), { $aijson:"1.0", kind:"footer", count:events.length }]
    .map(item => JSON.stringify(item)).join("\n") + "\n";
}
export function decodeEventStream(stream: string): AIEvent[] {
  const rows = stream.split(/\r?\n/).filter(Boolean).map(line => JSON.parse(line));
  if (rows[0]?.$aijson !== "1.0" || rows[0]?.kind !== "document") throw new Error("missing AIJSON 1.0 document envelope");
  const events = rows.filter(row => row.kind === "record").map(row => row.event as AIEvent);
  validateEvents(events);
  return events;
}
