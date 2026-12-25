"""Formula analysis and A1 copy/fill translation; this module never evaluates formulas."""
from __future__ import annotations
import re
from typing import Any
from .workbook import Workbook
from .workbook_context import build_formula_graph

_TOKEN=re.compile(
    r'"(?:[^"]|"")*"'
    + r"|(?:(?:'(?:[^']|'')+'|[A-Za-z_][A-Za-z0-9_.]*)!)?\$?[A-Z]{1,3}\$?[1-9][0-9]*"
    + r"|'(?:[^']|'')*'"
    + r'|(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?'
    + r'|[A-Za-z_][A-Za-z0-9_.]*|\[[^\]]+\]|#REF!|#NAME\?|<=|>=|<>|[<>+\-*/^&%=(),:;{}! ]',
    re.I,
)
_CELL=re.compile(r'^(\$?)([A-Z]{1,3})(\$?)([1-9][0-9]*)$',re.I)
_VOLATILE={"NOW","TODAY","RAND","RANDBETWEEN","OFFSET","INDIRECT","CELL","INFO"}

def tokenize_formula(expression: str) -> list[dict[str,str]]:
    if not isinstance(expression,str) or len(expression)>32768: raise ValueError("formula must be <=32768 characters")
    result=[]; pos=0
    while pos<len(expression):
        match=_TOKEN.match(expression,pos)
        if not match: raise ValueError(f"unsupported formula token near {expression[pos:pos+24]!r}")
        token=match.group(); upper=token.upper()
        if token.startswith('"'): kind="string"
        elif token.startswith("'"): kind="quoted_sheet_or_name"
        elif re.fullmatch(r"(?:(?:\'(?:[^\']|\'\')+\'|[A-Za-z_][A-Za-z0-9_.]*)!)?\$?[A-Z]{1,3}\$?[1-9][0-9]*",token,re.I): kind="cell_reference"
        elif token.startswith("["): kind="external_or_structured_reference"
        elif re.fullmatch(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?",token): kind="numeric_literal"
        elif upper in _VOLATILE: kind="volatile_function"
        elif re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*",token,re.I): kind="identifier_or_function"
        elif token.isspace(): kind="whitespace"
        else: kind="operator"
        result.append({"type":kind,"value":token}); pos=match.end()
    return result

def translate_formula(expression: str, rows: int=0, columns: int=0) -> str:
    out=[]
    for item in tokenize_formula(expression):
        token=item["value"]
        if item["type"]!="cell_reference": out.append(token); continue
        prefix,cell=token.rsplit("!",1) if "!" in token else ("",token)
        if prefix: prefix+="!"
        match=_CELL.fullmatch(cell)
        if not match: out.append(token); continue
        abs_col,letters,abs_row,row=match.groups(); col=0
        for char in letters.upper(): col=col*26+ord(char)-64
        if not abs_col: col+=columns
        r=int(row)+(0 if abs_row else rows)
        if not 1<=col<=16384 or not 1<=r<=1048576: out.append("#REF!"); continue
        new=""; n=col
        while n: n,rem=divmod(n-1,26); new=chr(65+rem)+new
        out.append(f"{prefix}{abs_col}{new}{abs_row}{r}")
    return "".join(out)

def analyze_formula(expression: str, defined_names: dict[str, Any] | None = None) -> dict[str,Any]:
    tokens=tokenize_formula(expression); functions=[]; named=[]; structured=[]; external=[]
    names={key.casefold():value for key,value in (defined_names or {}).items()}
    for i,item in enumerate(tokens):
        if item["type"] in {"identifier_or_function","volatile_function"}:
            nxt=next((x for x in tokens[i+1:] if x["type"]!="whitespace"),None)
            if nxt and nxt["value"]=="(": functions.append(item["value"].upper())
            elif item["value"].casefold() in names:
                named.append({"name":item["value"],"target":names[item["value"].casefold()]})
    for i,item in enumerate(tokens):
        if item["type"]=="external_or_structured_reference":
            if "." in item["value"] or "/" in item["value"]: external.append(item["value"])
            elif i and tokens[i-1]["type"]=="identifier_or_function": structured.append(tokens[i-1]["value"]+item["value"])
            else: structured.append(item["value"])
    return {"tokens":tokens,"functions":sorted(set(functions)),
        "volatile":sorted(set(functions)&_VOLATILE),"named_references":named,
        "structured_references":sorted(set(structured)),"external_references":sorted(set(external)),
        "requires_advanced_parser":bool(structured or external or named)}

def _defined_name_index(workbook: Workbook) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for item in workbook.defined_names:
        if item.get("name"):
            result.setdefault(str(item["name"]).casefold(), []).append(item)
    return result


def _scoped_names(workbook: Workbook, sheet_index: int) -> dict[str, dict[str, Any]]:
    names = _defined_name_index(workbook)
    return {
        key: next((item for item in entries if item.get("local_sheet_id") == sheet_index),
                  next((item for item in entries if item.get("local_sheet_id") is None), entries[0]))
        for key, entries in names.items()
    }


def _named_target_cells(name: dict[str, Any], current_sheet: str, workbook: Workbook,
                        seen: set[str] | None = None) -> list[str]:
    seen = set() if seen is None else seen
    key = f"{name.get('local_sheet_id')}:{str(name.get('name', '')).casefold()}"
    if key in seen:
        return []
    seen.add(key)
    target = str(name.get("attr_text", "")).strip().lstrip("=")
    if not target:
        return []
    references = _formula_references(target, current_sheet)
    cells: list[str] = []
    for reference in references:
        expanded = _expand_range(reference, 10_000)
        cells.extend(expanded if expanded else [reference])
    sheet_index = next((index for index, sheet in enumerate(workbook.sheets)
                        if sheet.name.casefold() == current_sheet.casefold()), 0)
    names = _scoped_names(workbook, sheet_index)
    analysis = analyze_formula(target, {item: value.get("attr_text")
                                        for item, value in names.items()})
    for reference in analysis["named_references"]:
        nested = names.get(reference["name"].casefold())
        if nested:
            cells.extend(_named_target_cells(nested, current_sheet, workbook, seen))
    return list(dict.fromkeys(cells))


def _add_named_dependencies(workbook: Workbook, graph: dict[str, Any]) -> dict[str, Any]:
    from .workbook_structured import iter_structured_references, structured_reference_cells
    graph.setdefault("unresolved_references", [])
    for sheet_index, sheet in enumerate(workbook.sheets):
        names = _scoped_names(workbook, sheet_index)
        name_map = {key: item.get("attr_text") for key, item in names.items()}
        for cell in sheet.cells:
            if not cell.formula:
                continue
            formula_node = f"{sheet.name}!{cell.address}"
            analysis = analyze_formula(cell.formula.expression, name_map)
            for reference in analysis["named_references"]:
                definition = names.get(reference["name"].casefold())
                if not definition:
                    continue
                for target in _named_target_cells(definition, sheet.name, workbook):
                    graph["dependencies"].setdefault(formula_node, []).append(target)
                    graph["dependents"].setdefault(target, []).append(formula_node)
            for table_name, qualifier, column_name, _, _ in iter_structured_references(cell.formula.expression):
                try:
                    target_sheet, addresses = structured_reference_cells(
                        workbook, current_sheet=sheet.name, current_address=cell.address,
                        table_name=table_name, column_name=column_name, qualifier=qualifier)
                    for address in addresses:
                        target = f"{target_sheet}!{address}"
                        graph["dependencies"].setdefault(formula_node, []).append(target)
                        graph["dependents"].setdefault(target, []).append(formula_node)
                except (KeyError, TypeError, ValueError) as exc:
                    graph["unresolved_references"].append({
                        "formula": formula_node, "table": table_name,
                        "column": column_name, "message": str(exc),
                    })
    graph["dependencies"] = {
        key: list(dict.fromkeys(value)) for key, value in graph["dependencies"].items()
    }
    graph["dependents"] = {
        key: sorted(set(value)) for key, value in graph["dependents"].items()
    }
    formula_nodes = set(graph["dependencies"])
    adjacency = {node: [ref for ref in refs if ref in formula_nodes]
                 for node, refs in graph["dependencies"].items()}
    visiting: list[str] = []
    visited: set[str] = set()
    cycles: list[list[str]] = []

    def visit(node: str) -> None:
        if node in visiting:
            cycle = visiting[visiting.index(node):] + [node]
            if cycle not in cycles:
                cycles.append(cycle)
            return
        if node in visited:
            return
        visiting.append(node)
        for dependency in adjacency.get(node, []):
            visit(dependency)
        visiting.pop()
        visited.add(node)

    for node in sorted(adjacency):
        visit(node)
    graph["cycles"] = cycles
    return graph


def formula_impact(workbook: Workbook, changed_cells: list[str]) -> dict[str, Any]:
    graph = _add_named_dependencies(workbook, build_formula_graph(workbook))
    queue = list(dict.fromkeys(changed_cells))
    seen: set[str] = set()
    while queue:
        current = queue.pop(0)
        for dependent in graph["dependents"].get(current, []):
            if dependent not in seen:
                seen.add(dependent)
                queue.append(dependent)
    return {"changed": changed_cells, "affected_formulas": sorted(seen),
            "cycles": graph["cycles"],
            "unresolved_references": graph.get("unresolved_references", [])}

def plan_incremental_recalculation(workbook: Workbook, changed_cells: list[str]) -> dict[str,Any]:
    """Return affected formulas in dependency order; execution remains opt-in."""
    impact=formula_impact(workbook,changed_cells)
    affected=set(impact["affected_formulas"]); graph=_add_named_dependencies(workbook, build_formula_graph(workbook))
    ordered=[]; visited=set(); active=set()
    def visit(node):
        if node in visited or node in active:return
        active.add(node)
        for dep in graph["dependencies"].get(node,[]):
            if dep in affected:visit(dep)
        active.remove(node);visited.add(node);ordered.append(node)
    for node in sorted(affected):visit(node)
    volatile=[]
    for sheet in workbook.sheets:
        for cell in sheet.cells:
            if cell.formula and analyze_formula(cell.formula.expression)["volatile"]:
                node=f"{sheet.name}!{cell.address}"
                if node not in ordered:volatile.append(node)
    return {"changed":changed_cells,"recalculate_in_order":ordered,
            "volatile_formulas":sorted(volatile),"cycles":impact["cycles"]}

def analyze_workbook_formulas(workbook: Workbook) -> dict[str,Any]:
    graph=_add_named_dependencies(workbook, build_formula_graph(workbook)); formulas={}
    for index, sheet in enumerate(workbook.sheets):
        name_map={key:value.get("attr_text") for key,value in _scoped_names(workbook,index).items()}
        for cell in sheet.cells:
            if cell.formula:formulas[f"{sheet.name}!{cell.address}"]=analyze_formula(cell.formula.expression,name_map)
    return {"graph":graph,"formulas":formulas,"defined_names":list(workbook.defined_names),
            "volatile_formulas":sorted(k for k,v in formulas.items() if v["volatile"])}
