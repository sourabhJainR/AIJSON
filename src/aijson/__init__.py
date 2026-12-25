"""AIJSON: canonical event and structured-data interchange."""
from .codec import AIJSONDecodeError, AIJSONError, dumps, iter_encode, iter_records, loads, write_records
from .converters import (
    convert, from_csv, from_json, from_ndjson, from_toon, from_xml, from_xlsx, from_yaml,
    to_csv, to_json, to_ndjson, to_toon, to_xml, to_xlsx, to_yaml,
)
from .events import (
    AIEvent, Actor, ContentPart, Tool, validate_event, validate_event_dict, validate_events,
)
from .models import Document, FORMAT_VERSION, Record
from .token_selection import FormatCandidate, FormatSelection, select_format
from .validation import SchemaValidationError, validate
from .spreadsheet import estimate_layout_tokens, formula_dependencies
from .workbook import (
    WORKBOOK_MODEL_VERSION, Cell, ConversionIssue, ConversionReport, Formula, Sheet, Workbook,
)
from .workbook_xlsx import from_xlsx as read_workbook_xlsx, to_xlsx as write_workbook_xlsx
from .workbook_calc import FormulaError, calculate_sheet, calculate_workbook
from .formula_functions import FUNCTION_REGISTRY, formula_function_registry
from .workbook_ops import (
    append_rows, filter_rows, get_cell, iter_range, set_formula, set_value,
    sort_rows, workbook_from_records, workbook_to_records,
)

__all__ = [
    "AIJSONDecodeError", "AIJSONError", "Document", "Record", "FORMAT_VERSION",
    "AIEvent", "Actor", "ContentPart", "Tool", "validate_event", "validate_event_dict",
    "validate_events", "SchemaValidationError", "validate", "dumps", "loads",
    "iter_encode", "iter_records", "write_records", "convert", "from_csv", "to_csv",
    "from_json", "to_json", "from_xml", "to_xml", "from_xlsx", "to_xlsx",
    "from_yaml", "to_yaml", "from_ndjson", "to_ndjson", "from_toon", "to_toon",
    "FormatCandidate", "FormatSelection", "select_format",
    "estimate_layout_tokens", "formula_dependencies",
    "WORKBOOK_MODEL_VERSION", "Workbook", "Sheet", "Cell", "Formula",
    "ConversionIssue", "ConversionReport", "read_workbook_xlsx", "write_workbook_xlsx",
    "FormulaError", "calculate_sheet", "calculate_workbook", "FUNCTION_REGISTRY", "formula_function_registry", "get_cell", "set_value", "set_formula",
    "iter_range", "append_rows", "filter_rows", "sort_rows",
    "workbook_from_records", "workbook_to_records",
]

from .workbook_context import build_formula_graph, render_workbook_context

__all__ += ["build_formula_graph", "render_workbook_context"]

from .workbook_changes import PatchConflict, apply_workbook_patch, diff_workbooks, invert_workbook_patch, validate_workbook_patch, workbook_digest
from .formula_intelligence import analyze_formula, analyze_workbook_formulas, formula_impact, plan_incremental_recalculation, tokenize_formula, translate_formula
from .workbook_ods import from_ods as read_workbook_ods, to_ods as write_workbook_ods
from .workbook_google_sheets import from_google_sheets as read_workbook_google_sheets, to_google_sheets as write_workbook_google_sheets
from .workbook_interchange import (iter_delimited_rows, read_delimited_workbook, write_delimited_workbook, read_html_tables, write_html_table)
from .workbook_xls import from_xls as read_workbook_xls, to_xls as write_workbook_xls
from .workbook_workflows import query_range, profile_range, infer_schema, validate_range, preview_transform, approve_transform, explain_formula
from .workbook_assistant import WorkbookProvider, GoogleSheetsConnector, propose_workbook_action
from .workbook_capabilities import ADAPTER_CAPABILITIES, adapter_capabilities, conversion_loss_matrix
__all__ += [
    "PatchConflict", "apply_workbook_patch", "diff_workbooks", "invert_workbook_patch",
    "validate_workbook_patch", "workbook_digest", "analyze_formula",
    "analyze_workbook_formulas", "formula_impact", "plan_incremental_recalculation",
    "tokenize_formula", "translate_formula", "read_workbook_ods", "write_workbook_ods",
    "read_workbook_google_sheets", "write_workbook_google_sheets", "iter_delimited_rows",
    "read_delimited_workbook", "write_delimited_workbook", "read_html_tables",
    "write_html_table", "read_workbook_xls", "write_workbook_xls", "query_range",
    "profile_range", "preview_transform", "approve_transform", "explain_formula",
]

__all__ += ["infer_schema", "validate_range", "WorkbookProvider", "GoogleSheetsConnector", "propose_workbook_action", "ADAPTER_CAPABILITIES", "adapter_capabilities", "conversion_loss_matrix"]
