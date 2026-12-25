"""Conflict-aware deterministic workbook patches."""
from __future__ import annotations
import hashlib, json
from copy import deepcopy
from typing import Any
from .workbook import Workbook

class PatchConflict(ValueError):
    """Patch base or operation precondition no longer matches."""

def validate_workbook_patch(patch: dict[str, Any]) -> None:
    if not isinstance(patch, dict) or patch.get("$aijson") != "1.0" or patch.get("kind") != "workbook_patch":
        raise ValueError("expected AIJSON 1.0 workbook_patch")
    for key in ("base_digest", "target_digest"):
        value = patch.get(key)
        if not isinstance(value, str) or len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError(f"{key} must be lowercase SHA-256 hex")
    if not isinstance(patch.get("operations"), list):
        raise ValueError("patch.operations must be an array")
    supported = {"add_sheet", "delete_sheet", "rename_sheet", "reorder_sheets", "set_cell", "delete_cell", "set_sheet_property", "set_workbook_metadata"}
    for operation in patch["operations"]:
        if not isinstance(operation, dict) or operation.get("op") not in supported:
            raise ValueError("unsupported workbook patch operation")
        if operation["op"] in {"delete_sheet", "rename_sheet", "set_cell", "delete_cell", "set_sheet_property"}:
            if not isinstance(operation.get("sheet_id"), str) or not operation["sheet_id"]:
                raise ValueError("operation requires sheet_id")
        if operation["op"] in {"set_cell", "delete_cell"}:
            from .workbook import _validate_address
            _validate_address(operation.get("address"))
        if operation["op"] == "set_cell" and not isinstance(operation.get("cell"), dict):
            raise ValueError("set_cell requires cell object")
        if operation["op"] == "add_sheet" and not isinstance(operation.get("sheet"), dict):
            raise ValueError("add_sheet requires sheet object")
        if operation["op"] == "reorder_sheets":
            before, after = operation.get("before"), operation.get("order")
            if not isinstance(before, list) or not isinstance(after, list) or not all(isinstance(x, str) for x in before + after):
                raise ValueError("reorder_sheets requires before and order arrays of sheet IDs")
            if len(before) != len(set(before)) or len(after) != len(set(after)) or set(before) != set(after):
                raise ValueError("reorder_sheets arrays must contain the same unique sheet IDs")


def workbook_digest(workbook: Workbook) -> str:
    raw=json.dumps(workbook.to_dict(),ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()

def _cells(sheet):
    return {c["address"]:c for c in sheet.get("cells",[])}

def diff_workbooks(before: Workbook, after: Workbook) -> dict[str,Any]:
    a,b=before.to_dict()["workbook"],after.to_dict()["workbook"]
    old={s["id"]:s for s in a["sheets"]}; new={s["id"]:s for s in b["sheets"]}
    ops=[]
    old_order=[s["id"] for s in a["sheets"]]; new_order=[s["id"] for s in b["sheets"]]
    for sid in sorted(set(old)|set(new)):
        x,y=old.get(sid),new.get(sid)
        if x is None: ops.append({"op":"add_sheet","sheet":deepcopy(y)}); continue
        if y is None: ops.append({"op":"delete_sheet","sheet_id":sid,"expected_name":x["name"]}); continue
        if x["name"]!=y["name"]: ops.append({"op":"rename_sheet","sheet_id":sid,"from":x["name"],"to":y["name"]})
        xc,yc=_cells(x),_cells(y)
        for address in sorted(set(xc)|set(yc)):
            if xc.get(address)==yc.get(address): continue
            if address not in yc: ops.append({"op":"delete_cell","sheet_id":sid,"address":address,"before":xc[address]})
            else: ops.append({"op":"set_cell","sheet_id":sid,"address":address,"before":xc.get(address),"cell":yc[address]})
        for key in sorted((set(x)|set(y))-{"id","name","cells"}):
            if x.get(key)!=y.get(key):
                ops.append({"op":"set_sheet_property","sheet_id":sid,"property":key,
                            "before":x.get(key),"present":key in y,"value":deepcopy(y.get(key))})
    post_add_delete=[sid for sid in old_order if sid in new] + sorted(set(new)-set(old))
    if post_add_delete != new_order:
        ops.append({"op":"reorder_sheets","before":post_add_delete,"order":new_order})
    am={k:v for k,v in a.items() if k!="sheets"}; bm={k:v for k,v in b.items() if k!="sheets"}
    if am!=bm: ops.append({"op":"set_workbook_metadata","before":am,"value":bm})
    return {"$aijson":"1.0","kind":"workbook_patch","base_digest":workbook_digest(before),
            "target_digest":workbook_digest(after),"operations":ops}

def apply_workbook_patch(workbook: Workbook, patch: dict[str,Any], *, verify_target=True) -> Workbook:
    validate_workbook_patch(patch)
    if workbook_digest(workbook)!=patch.get("base_digest"): raise PatchConflict("workbook base digest mismatch")
    data=deepcopy(workbook.to_dict()["workbook"]); sheets=data["sheets"]
    def sheet_by_id(sid):
        for s in sheets:
            if s["id"]==sid:return s
        raise PatchConflict(f"sheet not found: {sid}")
    for op in patch.get("operations",[]):
        kind=op.get("op")
        if kind=="add_sheet":
            s=deepcopy(op["sheet"])
            if any(x["id"]==s["id"] or x["name"].casefold()==s["name"].casefold() for x in sheets): raise PatchConflict("sheet already exists")
            sheets.append(s)
        elif kind=="delete_sheet":
            s=sheet_by_id(op["sheet_id"])
            if s["name"]!=op["expected_name"]: raise PatchConflict("sheet identity changed")
            sheets.remove(s)
        elif kind=="rename_sheet":
            s=sheet_by_id(op["sheet_id"])
            if s["name"]!=op["from"]: raise PatchConflict("sheet rename precondition failed")
            s["name"]=op["to"]
        elif kind=="reorder_sheets":
            current=[s["id"] for s in sheets]
            if current!=op["before"]: raise PatchConflict("worksheet order precondition failed")
            by_id={s["id"]:s for s in sheets}
            sheets[:]=[by_id[sid] for sid in op["order"]]
        elif kind in {"set_cell","delete_cell"}:
            s=sheet_by_id(op["sheet_id"]); current=_cells(s).get(op["address"])
            if current!=op.get("before"): raise PatchConflict(f"cell precondition failed: {s['name']}!{op['address']}")
            s["cells"]=[c for c in s.get("cells",[]) if c["address"]!=op["address"]]
            if kind=="set_cell": s["cells"].append(deepcopy(op["cell"]))
        elif kind=="set_sheet_property":
            s=sheet_by_id(op["sheet_id"]); key=op["property"]
            if s.get(key)!=op.get("before"): raise PatchConflict(f"sheet property precondition failed: {key}")
            if op.get("present",True): s[key]=deepcopy(op.get("value"))
            else: s.pop(key,None)
        elif kind=="set_workbook_metadata":
            current={k:v for k,v in data.items() if k!="sheets"}
            if current!=op.get("before"): raise PatchConflict("workbook metadata precondition failed")
            for key in list(data):
                if key!="sheets": data.pop(key)
            data.update(deepcopy(op["value"]))
        else: raise ValueError(f"unsupported patch operation: {kind!r}")
    result=Workbook.from_dict({"$aijson":"1.0","kind":"workbook","workbook":data})
    if verify_target and workbook_digest(result)!=patch.get("target_digest"): raise PatchConflict("patch target digest mismatch")
    return result

def invert_workbook_patch(before: Workbook, patch: dict[str,Any]) -> dict[str,Any]:
    return diff_workbooks(apply_workbook_patch(before,patch),before)
