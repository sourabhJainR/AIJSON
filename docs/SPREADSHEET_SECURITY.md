# AIJSON Spreadsheet Security Requirements

Spreadsheet files are untrusted input. The core model and adapters must treat formulas, links, macros, embedded objects and external connections as data.

## Mandatory controls

- Never execute formulas during parsing, validation or conversion.
- Never execute VBA, macros, Office scripts, embedded OLE objects or external data connections.
- Never fetch external workbook links, images, hyperlinks or data sources automatically.
- Enforce configurable limits for compressed and uncompressed package size, XML depth, relationship count, worksheet dimensions, cell count, string length and embedded media size.
- Reject path traversal and unsafe package relationship targets.
- Protect ZIP/XML parsing against decompression bombs, entity expansion and resource exhaustion.
- Do not trust declared content types or file extensions; validate package structure.
- Preserve unsupported constructs as opaque inert data only when size and package safety limits allow.
- Make any formula calculation an explicit optional capability with documented function coverage and no implicit network/file access.
- Provide conversion warnings for macros, external links, unsupported formulas and dropped features.

## Safe defaults

A default import is read-only and non-executing. A default export does not enable macros or external connections. Any future operation that changes a workbook should support preview and a deterministic change report.
