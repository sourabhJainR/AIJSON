import { readFileSync } from "node:fs";
import { validateEvent } from "../dist/index.js";

const suite = JSON.parse(readFileSync("../../conformance/vectors/events.json", "utf8"));
for (const vector of suite.vectors) {
  let accepted = true;
  try { validateEvent(vector.event); } catch { accepted = false; }
  if (accepted !== vector.valid) {
    throw new Error(`conformance vector ${vector.name}: expected valid=${vector.valid}, got ${accepted}`);
  }
}
console.log(`passed ${suite.vectors.length} shared AIJSON event vectors`);
