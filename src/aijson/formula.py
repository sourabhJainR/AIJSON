from __future__ import annotations

import ast
import math
import operator
from typing import Any, Mapping

class FormulaError(ValueError):
    pass

_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
           ast.Mod: operator.mod, ast.Pow: operator.pow}
_CMPOPS = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
           ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}
_FUNCTIONS = {"abs": abs, "min": min, "max": max, "round": round, "sum": sum}


def evaluate(expression: str, values: Mapping[str, Any], *, max_power: int = 1000) -> Any:
    """Evaluate a deliberately small expression language without eval or attribute access."""
    if not isinstance(expression, str) or len(expression) > 4096:
        raise FormulaError("Formula must be a string of at most 4096 characters")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise FormulaError(f"Invalid formula: {exc.msg}") from exc

    def visit(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, bool, str, type(None))):
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise FormulaError(f"Unknown field: {node.id}")
            return values[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > max_power:
                raise FormulaError("Exponent exceeds configured limit")
            try:
                result = _BINOPS[type(node.op)](left, right)
            except (ArithmeticError, TypeError, ValueError) as exc:
                raise FormulaError(str(exc)) from exc
            if isinstance(result, (int, float)) and not math.isfinite(result):
                raise FormulaError("Non-finite formula result")
            return result
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub, ast.Not)):
            value = visit(node.operand)
            return {ast.UAdd: operator.pos, ast.USub: operator.neg, ast.Not: operator.not_}[type(node.op)](value)
        if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            values_iter = [visit(value) for value in node.values]
            return all(values_iter) if isinstance(node.op, ast.And) else any(values_iter)
        if isinstance(node, ast.Compare):
            left = visit(node.left)
            for op, comparator in zip(node.ops, node.comparators):
                if type(op) not in _CMPOPS or not _CMPOPS[type(op)](left, visit(comparator)):
                    return False
                left = visit(comparator)
            return True
        if isinstance(node, ast.IfExp):
            return visit(node.body if visit(node.test) else node.orelse)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS and not node.keywords:
            return _FUNCTIONS[node.func.id](*(visit(arg) for arg in node.args))
        raise FormulaError(f"Unsupported formula syntax: {type(node).__name__}")

    return visit(tree)


def evaluate_fields(data: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy with top-level {$formula: ...} fields evaluated in dependency order."""
    result = dict(data)
    pending = {key: value["$formula"] for key, value in result.items()
               if isinstance(value, dict) and set(value) == {"$formula"}}
    while pending:
        progressed = False
        for key, expression in list(pending.items()):
            try:
                result[key] = evaluate(expression, result)
            except FormulaError as exc:
                if str(exc).startswith("Unknown field:"):
                    continue
                raise
            del pending[key]
            progressed = True
        if not progressed:
            raise FormulaError("Circular or unresolved formula dependencies: " + ", ".join(pending))
    return result
