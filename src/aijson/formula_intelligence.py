"""Formula analysis and A1 copy/fill translation; this module never evaluates formulas."""
from __future__ import annotations
import re
from typing import Any
from .workbook import Workbook
from .workbook_context import build_formula_graph

_TOKEN=re.compile(r'"(?:[^"]|"")*"|\'(?:[^\']|\'\')*\'|(?:[A-Za-z_][A-Za-z0-9_.]*!)?\$?[A-Z]{1,3}\$?[1-9][0-9]*|[A-Za-z_][A-Za-z0-9_.]*|\[[^\]]+\]|#REF!|#NAME\?|<=|>=|<>|[+\-*/^&%=(),:;{}! ]',re.I)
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
        elif re.fullmatch(r"(?:[A-Za-z_][A-Za-z0-9_.]*!)?\$?[A-Z]{1,3}\$?[1-9][0-9]*",token,re.I): kind="cell_reference"
        elif token.startswith("["): kind="external_or_structured_reference"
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

def analyze_formula(expression: str) -> dict[str,Any]:
    tokens=tokenize_formula(expression); functions=[]
    for i,item in enumerate(tokens[:-1]):
        if item["type"] in {"identifier_or_function","volatile_function"}:
            nxt=next((x for x in tokens[i+1:] if x["type"]!="whitespace"),None)
            if nxt and nxt["value"]=="(": functions.append(item["value"].upper())
    return {"tokens":tokens,"functions":sorted(set(functions)),
            "volatile":sorted(set(functions)&_VOLATILE),
            "external_references":[x["value"] for x in tokens if x["type"]=="external_or_structured_reference"],
            "requires_advanced_parser":any(x["type"] in {"quoted_sheet_or_name","external_or_structured_reference"} for x in tokens)}

def formula_impact(workbook: Workbook, changed_cells: list[str]) -> dict[str,Any]:
    graph=build_formula_graph(workbook); queue=list(dict.fromkeys(changed_cells)); seen=set()
    while queue:
        current=queue.pop(0)
        for dependent in graph["dependents"].get(current,[]):
            if dependent not in seen: seen.add(dependent); queue.append(dependent)
    return {"changed":changed_cells,"affected_formulas":sorted(seen),"cycles":graph["cycles"]}

def analyze_workbook_formulas(workbook: Workbook) -> dict[str,Any]:
    graph=build_formula_graph(workbook); formulas={}
    for sheet in workbook.sheets:
        for cell in sheet.cells:
            if cell.formula: formulas[f"{sheet.name}!{cell.address}"]=analyze_formula(cell.formula.expression)
    return {"graph":graph,"formulas":formulas,
            "volatile_formulas":sorted(k for k,v in formulas.items() if v["volatile"])}
