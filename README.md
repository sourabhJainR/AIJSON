# AIJSON

AIJSON is a provider-neutral standard for exchanging structured data and AI interaction events. It defines a versioned streaming JSONL wire format, a canonical event model, schema and formula conventions, and converters for common data formats. It does not require a specific AI provider, model, agent framework, tool runtime, or programming language.

## Provider streaming, multimodal fidelity and compatibility

The Python adapter package exposes incremental provider stream conversion alongside completed-response conversion:

```python
from aijson.adapters.streaming import from_stream, to_stream

# Feed arbitrarily split SSE text/byte chunks or decoded provider chunk dictionaries.
canonical_deltas = from_stream("openai", sse_chunks)
provider_sse = to_stream("anthropic", canonical_events)
```

Streaming adapters currently normalize common OpenAI Chat Completions deltas, Anthropic Messages events and Gemini content chunks. Text deltas are emitted as canonical message events. Partial tool arguments remain inert text fragments until the application assembles and validates them. The adapter does not execute tools.

Multimodal content normalization is available from `aijson.adapters.fidelity.normalize_content_part`. It retains typed text, image, audio, video and file content, including supplied MIME types, media references, timestamps and data. It never fetches media. Provider-only response fields are retained under `extensions.<provider>.unknown_fields` and restored by reverse adapters when possible.

Run the offline provider compatibility evaluation:

```bash
python -m evals.provider_compatibility
pytest
```

Sanitized response-shaped fixtures cover OpenAI Chat Completions, OpenAI Responses, Anthropic Messages and Google Gemini generateContent. These are compatibility regression fixtures, not live API certification; provider APIs evolve and unsupported fields should be added as new fixtures. See [CONFORMANCE.md](CONFORMANCE.md) for stream, multimodal and preservation requirements.


## XLSX layout and formula fidelity

The XLSX adapter preserves sparse worksheet presentation metadata alongside records. Hidden rows and columns remain present in the data model, while renderers can choose Excel-faithful visibility or data-oriented inspection. Non-default row/column dimensions, outline and collapsed states, merged ranges, freeze panes, gridlines, zoom and worksheet visibility are captured where supported. Default properties are omitted to keep the representation lean.

Formula cells are retained as inert `{"$formula":"=A1+B1"}` values. AIJSON also records direct cell-reference dependencies as a derived index, so downstream tools can trace cross-cell relationships without reparsing every formula. Import/export never recalculates formulas. The optional `estimate_layout_tokens(layout, model=...)` helper measures the compact layout payload with tiktoken when installed and otherwise reports a labelled byte-based estimate.

Install XLSX support with `pip install aijson[xlsx]`; install model-aware token counting with `pip install aijson[tokenizer]`.

AIJSON includes a versioned workbook model separate from the existing event and record APIs. It represents multiple sheets, sparse typed cells, formulas, cached formula results, styles, merges, validations, tables, dimensions and extension metadata.

Install XLSX support:

```bash
pip install "aijson[xlsx]"
```

Import and export a complete workbook:

```bash
aijson workbook import-xlsx source.xlsx workbook.aijson.json
aijson workbook export-xlsx workbook.aijson.json output.xlsx
```

Python API:

```python
from aijson import (
    read_workbook_xlsx, write_workbook_xlsx, set_value, set_formula,
    calculate_sheet, workbook_to_records,
)

workbook, import_report = read_workbook_xlsx("source.xlsx")
sheet = workbook.sheets[0]
set_value(sheet, "A1", "Updated")
set_formula(sheet, "D2", "=SUM(B2:C2)")

# Formula calculation is opt-in and supports a documented subset only.
calculated = calculate_sheet(sheet)
export_report = write_workbook_xlsx(workbook, "output.xlsx")
```

Unchanged imported workbooks can be emitted byte-for-byte using the retained opaque OOXML package. This preserves features that are not yet editable in the canonical model, including drawings and vendor-specific parts. Once a workbook is edited, the adapter rebuilds the supported workbook model and reports opaque features it cannot carry forward. Use `strict=True` or `--strict` to refuse a potentially lossy rebuild.

The formula engine is intentionally restricted and opt-in. It supports arithmetic, comparisons, ranges, and a small set of functions such as SUM, AVERAGE, MIN, MAX, COUNT, IF, AND, OR, ABS, ROUND, LEN and CONCAT. Unsupported functions return typed errors. It does not execute macros, external links, web functions or arbitrary code. It is not yet a complete Excel calculation engine.

The XLSX reader enforces compressed package, uncompressed package, ZIP-entry, compression-ratio and worksheet-cell limits. Formulas are imported as source expressions and are never evaluated during import. Formula cached results may not be available from the XLSX library. See [the spreadsheet model](docs/SPREADSHEET_MODEL.md), [compatibility roadmap](docs/SPREADSHEET_COMPATIBILITY_ROADMAP.md) and [security requirements](docs/SPREADSHEET_SECURITY.md) for exact compatibility boundaries.


## AI-ready workbook context and formula lineage

The canonical workbook model is separate from flat record conversion. For AI prompts and renderers, use a compact projection rather than serializing the entire workbook:

```python
from aijson import read_workbook_xlsx, render_workbook_context, build_formula_graph

workbook, import_report = read_workbook_xlsx("forecast.xlsx")
context, budget = render_workbook_context(
    workbook,
    sheets=["Forecast", "Assumptions"],
    ranges={"Forecast": "A1:H40"},
    visibility="all",       # hidden data stays available to the model
    max_tokens=6000,
    model="gpt-4o",
)
graph = build_formula_graph(workbook)
```

The projection uses short cell keys, emits layout metadata once per sheet, retains formulas and cached results separately, and attaches formula dependencies. Hidden rows and columns are included by default and identified in the layout block; use `visibility="visible"` only when an Excel-faithful visual projection is intended. Token budgets are measured against the serialized projection using the requested tokenizer when available, with an explicitly labelled estimate otherwise. The report identifies truncation and omitted cells.

Formula lineage resolves local and cross-sheet A1 references, quoted sheet names, ranges, dependents and cycles. It is an index over formula text, not a calculation engine. Formula execution remains opt-in through the restricted calculator.


## Workbook intelligence and interoperability

- **Semantic patches:** deterministic cell-level diffs, SHA-256 revision digests, stale-base rejection, per-operation preconditions and inverse patches for undo.
- **Formula intelligence:** lexical tokens, named-range recognition/resolution for supported A1 targets, structured/external-reference flags, volatile-function detection, copy/fill translation respecting absolute references, transitive impact and dependency-ordered incremental recalculation plans. Planning does not execute formulas.
- **ODS:** optional scalar workbook adapter (`pip install aijson[ods]`) with explicit loss reporting.
- **Google Sheets:** pure mapping to/from Sheets v4 resource JSON. The host application supplies OAuth, permissions and API transport; this library does not upload or create remote spreadsheets.
- **Benchmarks:** `python -m benchmarks.workbook_benchmark --rows 1000 --columns 12` measures bytes, tokenizer-specific token counts, parse time and representation fidelity. It does not claim model answer accuracy.

```python
from aijson import diff_workbooks, apply_workbook_patch, invert_workbook_patch
patch = diff_workbooks(original, edited)
updated = apply_workbook_patch(original, patch)  # stale base revisions are rejected
undo = invert_workbook_patch(original, patch)
restored = apply_workbook_patch(updated, undo)
```

A defensible task-quality benchmark is separate from serialization size: it requires labelled workbook questions and model/provider runs with fixed prompts and scoring.


## CSV, TSV and HTML table workbook adapters

The workbook interchange API includes bounded CSV/TSV import and export plus safe HTML table extraction:

```python
from aijson import (
    iter_delimited_rows, read_delimited_workbook, write_delimited_workbook,
    read_html_tables, write_html_table,
)

# Stream large delimited inputs row by row when workbook materialization is not needed.
for row in iter_delimited_rows("large-export.tsv", delimiter="\\t"):
    process(row)

book, report = read_delimited_workbook("export.csv")
write_delimited_workbook(book, "roundtrip.csv")
tables, html_report = read_html_tables("report.html")
```

CSV/TSV preserve text and ordering, not cell types or workbook presentation. Formula-looking text remains inert and is never evaluated. HTML import extracts table text only; scripts, styles, links and embedded content are ignored. Every workbook conversion returns a loss report, and strict delimited export rejects a lossy conversion.


## Legacy XLS support

The optional BIFF8 adapter reads and writes scalar values in legacy `.xls` files:

```bash
pip install "aijson[xls]"
```

```python
from aijson import read_workbook_xls, write_workbook_xls

workbook, import_report = read_workbook_xls("legacy.xls")
export_report = write_workbook_xls(workbook, "output.xls")
```

The adapter is intentionally not presented as full Excel fidelity. Formula source, rich styles, drawings, macros, validation and advanced workbook metadata are not fully mapped. Formulas are written as inert text rather than compiled into BIFF formula records. Conversion reports disclose these limits; strict export rejects lossy output.


## Offline workbook intelligence and approved transformations

AIJSON exposes deterministic workbook queries, data profiling, formula explanations and a preview/approval workflow without requiring a model or network connection:

```python
from aijson import query_range, profile_range, preview_transform, approve_transform

result = query_range(workbook, sheet="Forecast", reference="A1:H40")
profile = profile_range(workbook, sheet="Forecast", reference="D2:D500")

preview = preview_transform(workbook, [
    {"op": "set_value", "sheet": "Forecast", "address": "D2", "value": 125}
])
# The source workbook remains unchanged until approval.
updated = approve_transform(workbook, preview, approved=True)
```

Queries return sheet/cell provenance and a source workbook digest. Profiling reports type counts, blanks, distinct values, numeric summaries and IQR outliers. Transformation previews contain a deterministic semantic patch and require explicit approval; stale previews are rejected. Formula explanations are lexical only and never calculate or execute formulas. An LLM can be used by a host application to propose query or edit plans, but those plans must pass the same validation and approval path.


The restricted calculator now supports lazy `IF` branch evaluation and workbook-level local/cross-sheet A1 references, including quoted worksheet names, bounded ranges, and lazy `IF` / `IFERROR` evaluation:

```python
from aijson import calculate_workbook

results = calculate_workbook(workbook)
```

This remains a deliberately limited formula engine. Unsupported names, external references and unsupported functions return typed errors; formula import remains inert and no macros, network calls or external workbook links are executed.


## Workbook presentation fidelity

The canonical workbook model uses sparse cells and shared style IDs. XLSX import/export preserves the modeled presentation features below:

- Shared fonts, fills, borders, alignments, number formats and protection styles.
- Rich-text runs, conditional-formatting rules and differential styles.
- Data validation, hyperlinks, comments and cell-level style assignments.
- Sheet and workbook protection metadata, row/column dimensions, hidden state, views and freeze panes.
- Page setup, margins, print options, print areas and print titles.
- Auto-filter and sort metadata, full table definitions, totals-row and table-column metadata.
- Workbook and worksheet defined names.
- Charts as editable chart XML definitions and images as embedded media with drawing anchors.

Unmodeled OOXML parts (for example pivot caches, slicers, macros, external links, ActiveX and unsupported shapes) are retained as inert source-package data. An unchanged imported workbook can be written byte-for-byte. When an edit requires rebuilding the package, each detected unsupported part is reported; `strict=True` rejects the export rather than silently dropping it. This is a loss-aware subset, not a claim of complete Excel fidelity.

## Formula calculation and compatibility

Formula source is preserved and import never evaluates formulas. The opt-in calculation engine supports local and quoted cross-sheet A1 references, absolute references, workbook and sheet-scoped defined names, table structured references (including data/header/all and current-row column references), bounded ranges, cycle detection, and lazy `IF`, `IFERROR` and `IFNA`.

The function capability manifest is available from `formula_function_registry()` or `FUNCTION_REGISTRY`. The initial deterministic function groups include logical, math, text, date/time, lookup/reference and statistical operations (for example `SUM`, `AVERAGE`, `COUNTIF`, `DATE`, `INDEX`, `MATCH`, `VLOOKUP`, `XLOOKUP`, `MEDIAN`, and `STDEV.S`). Unsupported functions and external references return typed errors. Calculation limits for formula count, dependency depth and expanded range size can be configured. This is not an Excel calculation engine; volatile functions, unsupported compatibility details and advanced array/dynamic formula behavior are not executed.

## Provider-assisted workbook workflows

The core range query, profiling, formula explanation, transformation preview and patch/undo APIs work offline. An optional host-provided model can be passed to `propose_workbook_action`; its response is validated against a small allow-list. It can return read-only queries or proposed edits, but it cannot approve or apply them. Edits remain deterministic previews with base/target digests and an inverse patch until `approve_transform(..., approved=True)` is called.

`GoogleSheetsConnector` provides an optional transport hook around the Google Sheets resource mapper. The host application supplies authenticated read/write transport and credentials explicitly. Cloud writes require `approved=True`; AIJSON does not acquire OAuth tokens or make network requests during local workbook import.


Offline data-quality APIs also include `infer_schema(workbook, sheet=..., reference=...)` and `validate_range(..., rules=...)`. Validation rules are declarative (required/type/min/max/max_length/allowed_values) and findings include exact cell provenance. Adapter scope is available through `adapter_capabilities()`; `conversion_loss_matrix(source, target)` compares declared format support before conversion.
