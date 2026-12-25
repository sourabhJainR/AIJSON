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

export type WorkbookCellValue = { type: string; value?: unknown; [key: string]: unknown };
export type WorkbookFormula = { expression: string; dialect?: string; cached_value?: WorkbookCellValue; attributes?: Record<string, unknown>; extensions?: Record<string, unknown> };
export type WorkbookCell = { address: string; value?: WorkbookCellValue; formula?: WorkbookFormula; style_id?: string; hyperlink?: Record<string, unknown>; comment?: Record<string, unknown>; extensions?: Record<string, unknown> };
export type WorkbookSheet = { id: string; name: string; kind?: string; visibility?: "visible" | "hidden" | "very_hidden"; cells?: WorkbookCell[]; merges?: string[]; dimensions?: Record<string, unknown>; tables?: Record<string, unknown>[]; validations?: Record<string, unknown>[]; conditional_formats?: Record<string, unknown>[]; drawings?: Record<string, unknown>[]; extensions?: Record<string, unknown> };
export type Workbook = { "$aijson": "1.0"; kind: "workbook"; workbook: { version?: "1.0"; id?: string; title?: string; date_system?: "1900" | "1904"; locale?: string; sheets: WorkbookSheet[]; calculation?: Record<string, unknown>; styles?: Record<string, unknown>; defined_names?: Record<string, unknown>[]; properties?: Record<string, unknown>; extensions?: Record<string, unknown> } };

function columnNumber(letters: string): number {
  let value = 0;
  for (const char of letters.toUpperCase()) value = value * 26 + char.charCodeAt(0) - 64;
  return value;
}
function validCellAddress(address: string): boolean {
  const match = /^\$?([A-Z]{1,3})\$?([1-9][0-9]*)$/i.exec(address);
  return !!match && columnNumber(match[1]) <= 16384 && Number(match[2]) <= 1048576;
}
export function validateWorkbook(input: unknown): asserts input is Workbook {
  if (!input || typeof input !== "object") throw new Error("workbook payload must be an object");
  const root = input as Record<string, unknown>;
  if (root["$aijson"] !== "1.0" || root.kind !== "workbook" || !root.workbook || typeof root.workbook !== "object") throw new Error("expected AIJSON 1.0 workbook envelope");
  const data = root.workbook as Record<string, unknown>;
  if (Object.prototype.hasOwnProperty.call(data, "version") && data.version !== "1.0") throw new Error("workbook.version must be the string \"1.0\"");
  if (data.date_system !== undefined && data.date_system !== "1900" && data.date_system !== "1904") throw new Error("invalid workbook date_system");
  if (!Array.isArray(data.sheets)) throw new Error("workbook.sheets must be an array");
  const ids = new Set<string>(), names = new Set<string>();
  for (const sheetValue of data.sheets) {
    if (!sheetValue || typeof sheetValue !== "object") throw new Error("sheet must be an object");
    const sheet = sheetValue as Record<string, unknown>;
    if (typeof sheet.id !== "string" || !sheet.id.trim()) throw new Error("sheet.id must be non-empty");
    if (typeof sheet.name !== "string" || !sheet.name || sheet.name.length > 31 || /[\[\]:*?\\/]/.test(sheet.name)) throw new Error("invalid worksheet name");
    if (ids.has(sheet.id) || names.has(sheet.name.toLocaleLowerCase("en-US"))) throw new Error("worksheet IDs and names must be unique");
    ids.add(sheet.id); names.add(sheet.name.toLocaleLowerCase("en-US"));
    if (sheet.visibility !== undefined && !["visible", "hidden", "very_hidden"].includes(String(sheet.visibility))) throw new Error("invalid sheet visibility");
    const cells = sheet.cells ?? [];
    if (!Array.isArray(cells)) throw new Error("sheet.cells must be an array");
    const addresses = new Set<string>();
    for (const cellValue of cells) {
      if (!cellValue || typeof cellValue !== "object") throw new Error("cell must be an object");
      const cell = cellValue as Record<string, unknown>;
      if (typeof cell.address !== "string" || !validCellAddress(cell.address)) throw new Error("invalid or out-of-bounds A1 cell address");
      const address = cell.address.replaceAll("$", "").toUpperCase().replace(/([A-Z]+)0*([1-9][0-9]*)/, "$1$2");
      if (addresses.has(address)) throw new Error("duplicate cell address");
      addresses.add(address);
      if (cell.value !== undefined && (!cell.value || typeof cell.value !== "object" || typeof (cell.value as Record<string, unknown>).type !== "string")) throw new Error("cell.value must be a typed value object");
      if (cell.formula !== undefined && (!cell.formula || typeof cell.formula !== "object" || typeof (cell.formula as Record<string, unknown>).expression !== "string" || !(cell.formula as Record<string, unknown>).expression)) throw new Error("formula.expression must be non-empty");
    }
  }
}
export function encodeWorkbook(workbook: Workbook): string {
  validateWorkbook(workbook);
  return JSON.stringify(workbook);
}
export function decodeWorkbook(input: string): Workbook {
  const value: unknown = JSON.parse(input);
  validateWorkbook(value);
  return value;
}

export type WorkbookPatch = { "$aijson": "1.0"; kind: "workbook_patch"; base_digest: string; target_digest: string; operations: Record<string, unknown>[] };
export function validateWorkbookPatch(input: unknown): asserts input is WorkbookPatch {
  if (!input || typeof input !== "object") throw new Error("workbook patch must be an object");
  const patch = input as Record<string, unknown>;
  if (patch["$aijson"] !== "1.0" || patch.kind !== "workbook_patch") throw new Error("expected AIJSON 1.0 workbook_patch");
  for (const key of ["base_digest", "target_digest"]) {
    if (typeof patch[key] !== "string" || !/^[a-f0-9]{64}$/.test(patch[key] as string)) throw new Error(key + " must be a lowercase SHA-256 hex digest");
  }
  if (!Array.isArray(patch.operations)) throw new Error("patch.operations must be an array");
  const supported = new Set(["add_sheet","delete_sheet","rename_sheet","reorder_sheets","set_cell","delete_cell","set_sheet_property","set_workbook_metadata"]);
  for (const operation of patch.operations) {
    if (!operation || typeof operation !== "object") throw new Error("patch operation must be an object");
    const op = operation as Record<string, unknown>;
    if (typeof op.op !== "string" || !supported.has(op.op)) throw new Error("unsupported workbook patch operation");
    if (["delete_sheet","rename_sheet","set_cell","delete_cell","set_sheet_property"].includes(op.op) && (typeof op.sheet_id !== "string" || !op.sheet_id)) throw new Error("operation requires sheet_id");
    if (["set_cell","delete_cell"].includes(op.op) && (typeof op.address !== "string" || !validCellAddress(op.address))) throw new Error("cell operation requires a valid A1 address");
    if (op.op === "set_cell" && (!op.cell || typeof op.cell !== "object")) throw new Error("set_cell requires cell object");
    if (op.op === "add_sheet" && (!op.sheet || typeof op.sheet !== "object")) throw new Error("add_sheet requires sheet object");
    if (op.op === "reorder_sheets") {
      const before = op.before, order = op.order;
      if (!Array.isArray(before) || !Array.isArray(order) ||
          !before.every(id => typeof id === "string") ||
          !order.every(id => typeof id === "string")) {
        throw new Error("reorder_sheets requires before and order arrays of sheet IDs");
      }
      if (new Set(before).size !== before.length || new Set(order).size !== order.length ||
          before.length !== order.length || before.some(id => !order.includes(id))) {
        throw new Error("reorder_sheets arrays must contain the same unique sheet IDs");
      }
    }
  }
}
