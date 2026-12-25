"""Provider-neutral workbook assistant and explicitly credentialed cloud adapter hooks.

AIJSON does not select a model, obtain credentials, or make network requests. A host
application injects a provider or transport. Model output is validated into a small
allow-listed plan; workbook mutations remain previews until separately approved.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping, Protocol

from .workbook import ConversionReport, Workbook
from .workbook_changes import workbook_digest
from .workbook_context import render_workbook_context
from .workbook_workflows import (
    explain_formula, infer_schema, preview_transform, profile_range, query_range, validate_range,
)


class WorkbookProvider(Protocol):
    def propose(self, request: Mapping[str, Any]) -> Mapping[str, Any]: ...


class GoogleSheetsTransport(Protocol):
    def read_resource(self, spreadsheet_id: str, credentials: Any) -> Mapping[str, Any]: ...
    def write_resource(self, spreadsheet_id: str, resource: Mapping[str, Any],
                       credentials: Any) -> Any: ...


def propose_workbook_action(
    workbook: Workbook,
    prompt: str,
    provider: WorkbookProvider | Callable[[Mapping[str, Any]], Mapping[str, Any]],
    *,
    max_context_tokens: int = 12_000,
) -> dict[str, Any]:
    """Ask an injected provider for a constrained plan and execute only read-only work."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8_000:
        raise ValueError("prompt must contain 1-8000 characters")
    if max_context_tokens < 100:
        raise ValueError("max_context_tokens must be at least 100")
    context, context_report = render_workbook_context(
        workbook, include_formulas=True, include_layout=True,
        max_tokens=max_context_tokens,
    )
    request = {
        "task": "propose_one_workbook_action",
        "prompt": prompt,
        "workbook_context": context,
        "allowed_operations": [
            "query_range", "profile_range", "infer_schema", "validate_range", "explain_formula", "transform",
            "formula_suggestion",
        ],
        "rules": [
            "Return one JSON object only; no code or tool calls.",
            "Never claim a change has been applied.",
            "Transformations must be returned as declarative operations for preview only.",
            "Use exact worksheet names and A1 references from the supplied workbook context.",
        ],
    }
    proposal = provider.propose(request) if hasattr(provider, "propose") else provider(request)
    if not isinstance(proposal, Mapping):
        raise TypeError("provider must return a JSON object")
    proposal = dict(proposal)
    operation = proposal.get("operation")
    if operation == "query_range":
        if set(proposal) != {"operation", "sheet", "range"}:
            raise ValueError("query_range plan requires operation, sheet and range")
        result = query_range(workbook, sheet=proposal["sheet"], reference=proposal["range"])
    elif operation == "profile_range":
        if set(proposal) != {"operation", "sheet", "range"}:
            raise ValueError("profile_range plan requires operation, sheet and range")
        result = profile_range(workbook, sheet=proposal["sheet"], reference=proposal["range"])
    elif operation == "infer_schema":
        if set(proposal) - {"operation", "sheet", "range", "header_row"} or not {"operation", "sheet", "range"} <= set(proposal):
            raise ValueError("infer_schema plan requires operation, sheet, range and optional header_row")
        result = infer_schema(workbook, sheet=proposal["sheet"], reference=proposal["range"],
                              header_row=proposal.get("header_row", 1))
    elif operation == "validate_range":
        if set(proposal) != {"operation", "sheet", "range", "rules"}:
            raise ValueError("validate_range plan requires operation, sheet, range and rules")
        result = validate_range(workbook, sheet=proposal["sheet"], reference=proposal["range"],
                                rules=proposal["rules"])
    elif operation == "explain_formula":
        if set(proposal) != {"operation", "formula"}:
            raise ValueError("explain_formula plan requires operation and formula")
        result = explain_formula(proposal["formula"])
    elif operation == "transform":
        if set(proposal) != {"operation", "operations"}:
            raise ValueError("transform plan requires operation and operations")
        result = preview_transform(workbook, proposal["operations"])
    elif operation == "formula_suggestion":
        if set(proposal) != {"operation", "sheet", "cell", "formula"}:
            raise ValueError("formula_suggestion plan requires operation, sheet, cell and formula")
        result = preview_transform(workbook, [{
            "op": "set_formula", "sheet": proposal["sheet"],
            "address": proposal["cell"], "expression": proposal["formula"],
        }])
    else:
        raise ValueError(f"unsupported workbook action: {operation!r}")
    return {
        "kind": "workbook_action_proposal",
        "operation": operation,
        "base_digest": workbook_digest(workbook),
        "context": context_report,
        "result": result,
        "requires_approval": operation in {"transform", "formula_suggestion"},
        "applied": False,
    }


class GoogleSheetsConnector:
    """Google Sheets v4 resource adapter using host-supplied authenticated transport."""

    def __init__(self, transport: GoogleSheetsTransport):
        if not callable(getattr(transport, "read_resource", None)) or not callable(
            getattr(transport, "write_resource", None)
        ):
            raise TypeError("transport must provide callable read_resource and write_resource methods")
        self.transport = transport

    @staticmethod
    def _credentials(credentials: Any) -> None:
        if credentials is None or not credentials:
            raise PermissionError("explicit Google Sheets credentials are required")

    def read_workbook(self, spreadsheet_id: str, *, credentials: Any):
        from .workbook_google_sheets import from_google_sheets

        self._credentials(credentials)
        if not spreadsheet_id:
            raise ValueError("spreadsheet_id is required")
        resource = self.transport.read_resource(spreadsheet_id, credentials)
        if not isinstance(resource, Mapping):
            raise TypeError("Google Sheets transport must return a resource object")
        return from_google_sheets(dict(resource))

    def write_workbook(self, spreadsheet_id: str, workbook: Workbook, *,
                       credentials: Any, approved: bool = False) -> ConversionReport:
        from .workbook_google_sheets import to_google_sheets

        self._credentials(credentials)
        if approved is not True:
            raise PermissionError("explicit approval is required before cloud workbook writes")
        if not spreadsheet_id:
            raise ValueError("spreadsheet_id is required")
        resource, report = to_google_sheets(workbook)
        resource["spreadsheetId"] = spreadsheet_id
        self.transport.write_resource(spreadsheet_id, resource, credentials)
        return report
