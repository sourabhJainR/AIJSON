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
    for i,item in enumerate(tokens[:-1]):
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

def _defined_name_index(workbook: Workbook) -> dict[str, dict[str, Any]]:
    return {str(item.get("name","")).casefold():item for item in workbook.defined_names if item.get("name")}

def _named_target_cells(name: dict[str, Any], current_sheet: str, workbook: Workbook) -> list[str]:
    target=str(name.get("attr_text","")).strip().lstrip("=")
    if "!" in target:
        sheet,reference=target.rsplit("!",1)
        sheet=sheet.strip("'").replace("''","'")
    else:
        index=name.get("local_sheet_id")
        sheet=workbook.sheets[index].name if isinstance(index,int) and 0<=index<len(workbook.sheets) else current_sheet
        reference=target
    match=re.fullmatch(r"\$?([A-Z]{1,3})\$?([1-9][0-9]*)(?::\$?([A-Z]{1,3})\$?([1-9][0-9]*))?",reference,re.I)
    if not match:return []
    c1,r1,c2,r2=match.groups(); c2=c2 or c1; r2=r2 or r1
    def colnum(s):
        n=0
        for ch in s.upper():n=n*26+ord(ch)-64
        return n
    x1,x2,y1,y2=colnum(c1),colnum(c2),int(r1),int(r2)
    if x2<x1 or y2<y1 or (x2-x1+1)*(y2-y1+1)>10000:return []
    def letters(n):
        out=""
        while n:n,rem=divmod(n-1,26);out=chr(65+rem)+out
        return out
    return [f"{sheet}!{letters(col)}{row}" for row in range(y1,y2+1) for col in range(x1,x2+1)]

def formula_impact(workbook: Workbook, changed_cells: list[str]) -> dict[str,Any]:
    graph=build_formula_graph(workbook); names=_defined_name_index(workbook)
    for sheet in workbook.sheets:
        for cell in sheet.cells:
            if not cell.formula:continue
            formula_node=f"{sheet.name}!{cell.address}"
            analysis=analyze_formula(cell.formula.expression,{k:v.get("attr_text") for k,v in names.items()})
            for reference in analysis["named_references"]:
                definition=names.get(reference["name"].casefold())
                if definition:
                    for target in _named_target_cells(definition,sheet.name,workbook):
                        graph["dependents"].setdefault(target,[]).append(formula_node)
    queue=list(dict.fromkeys(changed_cells)); seen=set()
    while queue:
        current=queue.pop(0)
        for dependent in graph["dependents"].get(current,[]):
            if dependent not in seen:seen.add(dependent);queue.append(dependent)
    return {"changed":changed_cells,"affected_formulas":sorted(seen),"cycles":graph["cycles"]}

def plan_incremental_recalculation(workbook: Workbook, changed_cells: list[str]) -> dict[str,Any]:
    """Return affected formulas in dependency order; execution remains opt-in."""
    impact=formula_impact(workbook,changed_cells)
    affected=set(impact["affected_formulas"]); graph=build_formula_graph(workbook)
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
    names=_defined_name_index(workbook)
    name_map={key:value.get("attr_text") for key,value in names.items()}
    graph=build_formula_graph(workbook); formulas={}
    for sheet in workbook.sheets:
        for cell in sheet.cells:
            if cell.formula:formulas[f"{sheet.name}!{cell.address}"]=analyze_formula(cell.formula.expression,name_map)
    return {"graph":graph,"formulas":formulas,"defined_names":list(workbook.defined_names),
            "volatile_formulas":sorted(k for k,v in formulas.items() if v["volatile"])}
