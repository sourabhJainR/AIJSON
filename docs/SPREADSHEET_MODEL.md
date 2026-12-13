# AIJSON Spreadsheet Model

## Purpose

AIJSON is a semantic, loss-aware spreadsheet interchange model. It is not an XLSX clone and it does not make JSON itself behave like a spreadsheet. A workbook is represented as a small set of explicit, composable objects that can be streamed, inspected, transformed and mapped to different spreadsheet applications.

The model MUST preserve meaning across supported adapters. When a target format cannot represent a feature, adapters MUST retain it in namespaced extensions where possible and MUST report any loss. They MUST NOT silently discard formulas, formatting, workbook structure or unknown source metadata.

## Design principles

1. **Workbook first:** sheets, cells, ranges and workbook metadata are first-class objects.
2. **Sparse by default:** empty cells need not be serialized; coordinates define placement.
3. **Typed values:** strings, booleans, numbers, dates, times, errors and blanks are distinct.
4. **Formula is data:** formulas are stored as source expressions, never executed while parsing or converting.
5. **Cached results:** formula results are separate from formula source and carry freshness/provenance metadata.
6. **Round-trip fidelity:** source-specific features are preserved in namespaced extensions.
7. **Streaming friendly:** large sheets can be read and written incrementally without materializing a full workbook.
8. **Modular capabilities:** formula engines, renderers, chart engines and file adapters are optional modules.
9. **Deterministic conversion:** conversion reports include preserved, transformed, unsupported and dropped features.
10. **No vendor lock-in:** the core model does not depend on openpyxl, LibreOffice, Microsoft Excel or a cloud service.

## Canonical structure

A workbook contains metadata, ordered sheets, named items, calculation settings and extensions.

- Workbook: stable ID, title, locale, date system, calculation settings, properties and extensions.
- Sheet: stable ID, name, kind, visibility, dimensions, rows/cells, tables, merges, validations, conditional formats, drawings and extensions.
- Cell: address, typed value, optional formula, cached result, style reference, hyperlink, comment and extensions.
- Range: sheet ID plus normalized rectangular coordinates.
- Style: shared font, fill, border, alignment, number format and protection definitions.
- Table: range, columns, header/totals settings, filters and style.
- Formula: expression, dialect, optional shared/array/dynamic metadata and cached result.
- Drawing: charts, images, shapes and anchors.

## Suggested JSON representation

The following is illustrative; the normative schema and versioned conformance vectors will be published separately.

```json
{
  "$aijson": "1.0",
  "kind": "workbook",
  "workbook": {
    "id": "sales",
    "date_system": "1900",
    "sheets": [
      {
        "id": "sheet-sales",
        "name": "Sales",
        "kind": "grid",
        "rows": [
          {
            "index": 1,
            "cells": [
              {"address": "A1", "value": {"type": "string", "value": "Product"}},
              {"address": "B1", "value": {"type": "string", "value": "Revenue"}}
            ]
          },
          {
            "index": 2,
            "cells": [
              {"address": "A2", "value": {"type": "string", "value": "Widget"}},
              {"address": "B2", "formula": {"expression": "=SUM(B3:B8}", "dialect": "excel-a1"},
              {"address": "C2", "value": {"type": "number", "value": 125.5}}
            ]
          }
        ]
      }
    ]
  }
}
```

## Cell value types

The initial normative set should include: blank, string, number, boolean, date, time, datetime, duration, error and rich_text. Numeric values should use a JSON number plus optional source lexical representation when exact decimal fidelity matters. Dates and times should use ISO 8601 values with explicit timezone semantics where applicable. Spreadsheet error values should be represented as typed errors, not strings.

## Formula model

Formula source and cached result are separate. Formula metadata should include dialect (initially Excel A1), expression, optional shared-formula group, array/dynamic-array flags and source attributes. A formula engine is a separate capability and MUST be opt-in. Import, validation, conversion and inspection MUST never evaluate formulas or external links.

The formula module should expose parsing, dependency extraction, function capability lookup and calculation through separate interfaces. Unknown functions and unsupported formula constructs must remain intact and be reported, not rewritten into guessed equivalents.

## Fidelity and extensions

Every object may carry an extensions map. Adapter-owned data MUST use reverse-domain or provider namespaces, for example `extensions.org.openxmlformats.spreadsheet`. Original XML fragments or opaque binary parts may be retained by package adapters when safe and practical. Unknown extension content is inert data.

## Compatibility levels

- **Level 0 — Tabular:** values in one rectangular table; CSV-like behavior.
- **Level 1 — Workbook structure:** multiple sheets, sparse cells, typed values, dimensions, hidden sheets and merged ranges.
- **Level 2 — Formula fidelity:** formula source, cached values, references, names and calculation settings.
- **Level 3 — Presentation:** styles, number formats, conditional formatting, validation, hyperlinks, comments, row/column dimensions.
- **Level 4 — Rich workbook:** tables, charts, images, drawings, external links and pivot metadata.
- **Level 5 — Advanced Excel fidelity:** macros/VBA preservation, slicers, Power Query, data model, pivot caches and newer dynamic features.

A compatibility level is a statement about preservation, not a claim that AIJSON implements the feature's runtime behavior. Reading/writing a feature and calculating/rendering it are separate capabilities.

## Adapter contract

Each adapter declares:
- Supported read and write features by compatibility level.
- Streaming and random-access capabilities.
- Fidelity limitations and loss codes.
- Whether it can preserve opaque package parts.
- Security constraints and optional dependencies.

A conversion report should list `preserved`, `transformed`, `unsupported`, `dropped` and `warnings`, with paths and reasons.

## Security

Adapters must defend against ZIP bombs, oversized XML, entity expansion, path traversal, malformed relationships and excessive dimensions. External links, macros, formulas, embedded objects and data connections remain inert. No automatic network access, macro execution, formula evaluation or embedded object execution is allowed.

## Versioning

The workbook model is versioned independently from the existing AIJSON event and record model. Backward-compatible optional fields may be added within a minor version. Changes to coordinate semantics, value typing or required fields require a major version. Readers should preserve unknown optional fields.
