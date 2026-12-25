import { readFileSync } from "node:fs";
import { validateEvent, validateWorkbook, encodeWorkbook, decodeWorkbook, validateWorkbookPatch } from "../dist/index.js";

const suite = JSON.parse(readFileSync("../../conformance/vectors/events.json", "utf8"));
for (const vector of suite.vectors) {
  let accepted = true;
  try { validateEvent(vector.event); } catch { accepted = false; }
  if (accepted !== vector.valid) {
    throw new Error(`conformance vector ${vector.name}: expected valid=${vector.valid}, got ${accepted}`);
  }
}
console.log(`passed ${suite.vectors.length} shared AIJSON event vectors`);

const workbookSuite = JSON.parse(readFileSync("../../conformance/vectors/workbook.json", "utf8"));
for (const vector of workbookSuite.vectors) {
  let accepted = true;
  try { validateWorkbook(vector.workbook); } catch { accepted = false; }
  if (accepted !== vector.valid) throw new Error(`workbook vector ${vector.name}: expected valid=${vector.valid}, got ${accepted}`);
  if (accepted) {
    const restored = decodeWorkbook(encodeWorkbook(vector.workbook));
    if (restored.workbook.sheets.length !== vector.workbook.workbook.sheets.length) throw new Error("workbook round-trip mismatch");
  }
}
console.log(`passed ${workbookSuite.vectors.length} shared AIJSON workbook vectors`);

const patchSuite = JSON.parse(readFileSync("../../conformance/vectors/workbook_patches.json", "utf8"));
for (const vector of patchSuite.vectors) {
  let accepted = true;
  try { validateWorkbookPatch(vector.patch); } catch { accepted = false; }
  if (accepted !== vector.valid) throw new Error(`patch vector ${vector.name}: expected valid=${vector.valid}, got ${accepted}`);
}

const validReorder = {
  $aijson: "1.0", kind: "workbook_patch",
  base_digest: "a".repeat(64), target_digest: "b".repeat(64),
  operations: [{ op: "reorder_sheets", before: ["sheet-a", "sheet-b"], order: ["sheet-b", "sheet-a"] }],
};
validateWorkbookPatch(validReorder);
const invalidReorder = {
  ...validReorder,
  operations: [{ op: "reorder_sheets", before: ["sheet-a", "sheet-a"], order: ["sheet-a", "sheet-b"] }],
};
let rejectedInvalidReorder = false;
try { validateWorkbookPatch(invalidReorder); } catch { rejectedInvalidReorder = true; }
if (!rejectedInvalidReorder) throw new Error("reorder_sheets must reject duplicate or mismatched IDs");
console.log("passed TypeScript reorder_sheets patch compatibility checks");
