"""Restricted, deterministic formula evaluation for AIJSON worksheets.

This is an opt-in calculation helper, not an Excel-complete calculation engine.
It never accesses files, networks, Python attributes or arbitrary callables.
"""
from __future__ import annotations

import re
from typing import Any

from .workbook import Sheet, _CELL_ADDRESS, _address_sort_key
from .formula_functions import RangeValue

_TOKEN = re.compile(
    r'\s*(?:(\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)|("(?:[^"]|"")*")|'
    r'(\$?[A-Za-z]{1,3}\$?[1-9][0-9]*)|([A-Za-z_][A-Za-z0-9_.]*)|'
    r'(<=|>=|<>|[+\-*/^&%=(),:<>]))'
)
_PRECEDENCE = {"=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1,
               "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5}


class FormulaError(ValueError):
    """Raised when a formula is invalid or cannot be calculated safely."""


class _Parser:
    def __init__(self, expression: str, resolve):
        if not isinstance(expression, str) or len(expression) > 32768:
            raise FormulaError("formula must be a string of at most 32768 characters")
        self.resolve = resolve
        self.tokens: list[tuple[str, str]] =
        position = 0
        while position < len(expression):
            match = _TOKEN.match(expression, position)
            if not match:
                raise FormulaError(f"unsupported formula syntax near {expression[position:position+20]!r}")
            number, string, ref, name, operator = match.groups()
            if number is not None:
                self.tokens.append(("number", number))
            elif string is not None:
                self.tokens.append(("string", string[1:-1].replace('""', '"')))
            elif ref is not None:
                self.tokens.append(("ref", ref.replace("$", "").upper()))
            elif name is not None:
                self.tokens.append(("name", name.upper()))
            else:
                self.tokens.append(("op", operator))
            position = match.end()
        self.tokens.append(("eof", ""))
        self.index = 0
        self.paren_depth = 0
        self.parse_depth = 0
        self.max_parse_depth = 256

    def peek(self) -> tuple[str, str]:
        return self.tokens[self.index]

    def take(self) -> tuple[str, str]:
        token = self.peek()
        self.index += 1
        if token == ("op", "("):
            self.paren_depth += 1
        elif token == ("op", ")"):
            self.paren_depth = max(0, self.paren_depth - 1)
        return token

    def skip_to_delimiter(self, base_depth: int, delimiters: set[tuple[str, str]]) -> tuple[str, str]:
        while self.peek()[0] != "eof":
            if self.paren_depth == base_depth and self.peek() in delimiters:
                return self.peek()
            self.take()
        return self.peek()

    def parse(self) -> Any:
        value = self.expression(0)
        if self.peek()[0] != "eof":
            raise FormulaError(f"unexpected token {self.peek()[1]!r}")
        return value

    def expression(self, minimum: int, *, evaluate: bool = True) -> Any:
        self.parse_depth += 1
        if self.parse_depth > self.max_parse_depth:
            self.parse_depth -= 1
            raise FormulaError("#NUM! parser nesting limit exceeded")
        try:
            return self._expression_inner(minimum, evaluate=evaluate)
        finally:
            self.parse_depth -= 1

    def _expression_inner(self, minimum: int, *, evaluate: bool = True) -> Any:
        left = self.primary(evaluate=evaluate)
        while self.peek()[0] == "op" and self.peek()[1] in _PRECEDENCE:
            operator = self.peek()[1]
            precedence = _PRECEDENCE[operator]
            if precedence < minimum:
                break
            self.take()
            right = self.expression(precedence + (0 if operator == "^" else 1),
                                    evaluate=evaluate)
            if evaluate:
                try:
                    left = self.apply(operator, left, right)
                except FormulaError:
                    raise
                except (ArithmeticError, TypeError, ValueError) as exc:
                    raise FormulaError("#VALUE!") from exc
            else:
                left = None
        while self.peek() == ("op", "%"):
            self.take()
            if evaluate:
                left = _number(left) / 100
        return left

    def primary(self, *, evaluate: bool = True) -> Any:
        kind, value = self.take()
        if kind == "number":
            return (float(value) if any(char in value for char in ".eE") else int(value)) if evaluate else None
        if kind == "string":
            return value if evaluate else None
        if kind == "ref":
            if self.peek() == ("op", ":"):
                self.take()
                next_kind, last = self.take()
                if next_kind != "ref":
                    raise FormulaError("range endpoint must be a cell reference")
                return self.resolve(value + ":" + last) if evaluate else None
            return self.resolve(value) if evaluate else None
        if kind == "name":
            if value in {"TRUE", "FALSE"}:
                return value == "TRUE" if evaluate else None
            if self.peek() != ("op", "("):
                if self.peek() == ("op", ":"):
                    self.take()
                    next_kind, last = self.take()
                    if next_kind not in {"name", "ref"}:
                        raise FormulaError("range endpoint must be a cell reference")
                    return self.resolve(value + ":" + last) if evaluate else None
                return self.resolve(value) if evaluate else None
            self.take()
            if value in {"ISERROR", "ISERR", "ISNA"}:
                base_depth = self.paren_depth
                try:
                    self.expression(0, evaluate=evaluate)
                    failed = False
                except FormulaError as exc:
                    failed = (str(exc) != "#N/A") if value == "ISERR" else (str(exc) == "#N/A") if value == "ISNA" else True
                    self.skip_to_delimiter(base_depth, {("op", ")")})
                if self.take() != ("op", ")"):
                    raise FormulaError("missing closing parenthesis")
                return failed if evaluate else None
            if value in {"IFERROR", "IFNA"}:
                base_depth = self.paren_depth
                try:
                    first_value = self.expression(0, evaluate=evaluate)
                except FormulaError as exc:
                    if value == "IFNA" and str(exc) != "#N/A":
                        raise
                    delimiter = self.skip_to_delimiter(base_depth, {("op", ","), ("op", ")")})
                    if delimiter != ("op", ","):
                        raise FormulaError(f"{value} requires a fallback value")
                    if self.take() != ("op", ","):
                        raise FormulaError("IFERROR expects a fallback value")
                    fallback = self.expression(0, evaluate=evaluate)
                    if self.take() != ("op", ")"):
                        raise FormulaError("missing closing parenthesis")
                    return fallback
                if self.take() != ("op", ","):
                    raise FormulaError(f"{value} expects two arguments")
                self.expression(0, evaluate=False)
                if self.take() != ("op", ")"):
                    raise FormulaError("missing closing parenthesis")
                return first_value
            if value == "IF":
                condition = self.expression(0, evaluate=evaluate)
                if self.take() != ("op", ","):
                    raise FormulaError("IF expects a condition and a true value")
                condition_value = bool(condition) if evaluate else False
                when_true = self.expression(0, evaluate=evaluate and condition_value)
                if self.peek() == ("op", ","):
                    self.take()
                    when_false = self.expression(0, evaluate=evaluate and not condition_value)
                else:
                    when_false = False
                if self.take() != ("op", ")"):
                    raise FormulaError("missing closing parenthesis")
                return (when_true if condition_value else when_false) if evaluate else None
            args = []
            if self.peek() != ("op", ")"):
                while True:
                    args.append(self.expression(0, evaluate=evaluate))
                    if self.peek() != ("op", ","):
                        break
                    self.take()
            if self.take() != ("op", ")"):
                raise FormulaError("missing closing parenthesis")
            return self.call(value, args) if evaluate else None
        if kind == "op" and value in {"+", "-"}:
            operand = self.expression(5, evaluate=evaluate)
            return (operand if value == "+" else -_number(operand)) if evaluate else None
        if kind == "op" and value == "(":
            result = self.expression(0, evaluate=evaluate)
            if self.take() != ("op", ")"):
                raise FormulaError("missing closing parenthesis")
            return result
        raise FormulaError(f"unexpected token: {value!r}")

    @staticmethod
    def apply(operator: str, left: Any, right: Any) -> Any:
        if operator == "&":
            return str(left if left is not None else "") + str(right if right is not None else "")
        if operator == "=":
            return left == right
        if operator == "<>":
            return left != right
        if operator == "<":
            return left < right
        if operator == ">":
            return left > right
        if operator == "<=":
            return left <= right
        if operator == ">=":
            return left >= right
        a, b = _number(left), _number(right)
        if operator == "+":
            return a + b
        if operator == "-":
            return a - b
        if operator == "*":
            return a * b
        if operator == "/":
            if b == 0:
                raise FormulaError("#DIV/0!")
            return a / b
        if operator == "^":
            return a ** b
        raise FormulaError(f"unsupported operator: {operator}")

    @staticmethod
    def call(name: str, args: list[Any]) -> Any:
        from .formula_functions import evaluate_function
        try:
            return evaluate_function(name, args)
        except (ValueError, ArithmeticError, TypeError, IndexError) as exc:
            raise FormulaError(str(exc)) from exc


def _number(value: Any) -> float | int:
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise FormulaError(f"value is not numeric: {value!r}") from exc


def calculate_sheet(sheet: Sheet, *, overwrite_cached: bool = True,
                    max_range_cells: int = 100_000, max_depth: int = 256,
                    max_formulas: int = 100_000) -> dict[str, dict[str, Any]]:
    """Calculate formulas in one sheet; unsupported functions return typed errors.

    Formula evaluation is explicitly opt-in. The supported function list is intentionally
    small and deterministic; this is not a replacement for Excel's calculation engine.
    """
    cells = {cell.address: cell for cell in sheet.cells}
    results: dict[str, dict[str, Any]] = {}
    active: set[str] = set()

    def resolve(reference: str) -> Any:
        if ":" in reference:
            start, end = reference.split(":", 1)
            a, b = _CELL_ADDRESS.fullmatch(start), _CELL_ADDRESS.fullmatch(end)
            if not a or not b:
                raise FormulaError(f"invalid range: {reference}")
            r1, r2 = int(a.group(2)), int(b.group(2))
            c1, c2 = _col(a.group(1)), _col(b.group(1))
            if r2 < r1 or c2 < c1 or (r2-r1+1)*(c2-c1+1) > max_range_cells:
                raise FormulaError("range is reversed or exceeds the configured cell limit")
            return RangeValue(tuple(tuple(resolve(f"{_letters(col)}{row}")
                    for col in range(c1, c2+1)) for row in range(r1, r2+1)))
        if not _CELL_ADDRESS.fullmatch(reference):
            raise FormulaError(f"unknown name or invalid reference: {reference}")
        cell = cells.get(reference)
        if cell is None:
            return None
        if cell.formula is not None:
            calculated = calculate(reference)
            if calculated.get("type") == "error":
                raise FormulaError(str(calculated.get("value")))
            return calculated.get("value")
        return cell.value.get("value") if cell.value else None

    def calculate(address: str) -> dict[str, Any]:
        if address in results:
            return results[address]
        if address in active:
            raise FormulaError("#CIRCULAR!")
        if len(active) >= max_depth:
            raise FormulaError("#NUM! calculation depth limit exceeded")
        cell = cells[address]
        if cell.formula is None:
            return cell.value or {"type": "blank", "value": None}
        active.add(address)
        try:
            expression = cell.formula.expression
            if expression.startswith("="):
                expression = expression[1:]
            value = _Parser(expression, resolve).parse()
            result = _formula_typed(value)
        except (FormulaError, ArithmeticError, ValueError, TypeError) as exc:
            result = {"type": "error", "value": str(exc) if str(exc).startswith("#") else "#VALUE!"}
        finally:
            active.discard(address)
        results[address] = result
        if overwrite_cached:
            cell.formula.cached_value = result
        return result

    formulas = [cell for cell in sheet.cells if cell.formula is not None]
    if len(formulas) > max_formulas:
        raise ValueError("worksheet formula count exceeds configured limit")
    for cell in sorted(formulas, key=lambda item: _address_sort_key(item.address)):
        calculate(cell.address)
    return results


def _col(letters: str) -> int:
    number = 0
    for char in letters.upper():
        number = number * 26 + ord(char) - 64
    return number


def _letters(number: int) -> str:
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def calculate_workbook(workbook, *, overwrite_cached: bool = True,
                       max_range_cells: int = 100_000, max_depth: int = 256,
                       max_formulas: int = 100_000) -> dict[str, dict[str, dict[str, Any]]]:
    """Calculate supported formulas across worksheets, including quoted sheet references.

    Formula source remains unchanged. Only the restricted parser and local workbook
    values are accessible; external references and unsupported functions fail closed.
    """
    sheet_by_name = {sheet.name.casefold(): sheet for sheet in workbook.sheets}
    sheet_index = {sheet.name.casefold(): index for index, sheet in enumerate(workbook.sheets)}
    aliases: dict[str, tuple[str, str]] = {}
    results: dict[str, dict[str, dict[str, Any]]] = {}
    active: set[tuple[str, str]] = set()
    active_names: set[tuple[str, str]] = set()
    structured_aliases: dict[str, RangeValue] = {}
    cells_by_sheet = {sheet.name.casefold(): {cell.address: cell for cell in sheet.cells}
                      for sheet in workbook.sheets}
    formula_count = sum(cell.formula is not None for sheet in workbook.sheets for cell in sheet.cells)
    if formula_count > max_formulas:
        raise ValueError("workbook formula count exceeds configured limit")
    defined_names = workbook.defined_names

    def rewrite(expression: str, current_sheet: str, current_address: str) -> str:
        from .workbook_structured import iter_structured_references, structured_reference_cells
        structured = {
            start: (table_name, qualifier, column_name, end)
            for table_name, qualifier, column_name, start, end
            in iter_structured_references(expression)
        }
        pattern = re.compile(
            r"'((?:[^']|'')+)'!\$?([A-Z]{1,3})\$?([1-9][0-9]*)"
            r"|([A-Za-z_][A-Za-z0-9_.]*)!\$?([A-Z]{1,3})\$?([1-9][0-9]*)",
            re.IGNORECASE,
        )
        output = []
        position = 0
        while position < len(expression):
            if position in structured:
                table_name, qualifier, column_name, end = structured[position]
                try:
                    target_sheet, addresses = structured_reference_cells(
                        workbook, current_sheet=current_sheet, current_address=current_address,
                        table_name=table_name, column_name=column_name, qualifier=qualifier)
                    if len(addresses) > max_range_cells:
                        raise FormulaError("structured table range exceeds the configured cell limit")
                    rows = []
                    for target_address in addresses:
                        item = calculate(target_sheet, target_address)
                        if item.get("type") == "error":
                            raise FormulaError(str(item.get("value")))
                        rows.append((item.get("value"),))
                    alias = f"_table_range_{len(structured_aliases)}"
                    structured_aliases[alias.upper()] = RangeValue(tuple(rows))
                    output.append(alias)
                    position = end
                    continue
                except (KeyError, TypeError, ValueError) as exc:
                    raise FormulaError(str(exc)) from exc
            if expression[position] == '"':
                end = position + 1
                while end < len(expression):
                    if expression[end] == '"':
                        if end + 1 < len(expression) and expression[end + 1] == '"':
                            end += 2
                            continue
                        end += 1
                        break
                    end += 1
                output.append(expression[position:end])
                position = end
                continue
            match = pattern.match(expression, position)
            if not match:
                output.append(expression[position])
                position += 1
                continue
            sheet_name = (match.group(1) or match.group(4)).replace("''", "'")
            column = match.group(2) or match.group(5)
            row = match.group(3) or match.group(6)
            key = sheet_name.casefold()
            if key not in sheet_by_name:
                raise FormulaError(f"unknown worksheet reference: {sheet_name}")
            alias = f"_s{sheet_index[key]}_{column.upper()}{int(row)}"
            aliases[alias.upper()] = (sheet_by_name[key].name, f"{column.upper()}{int(row)}")
            output.append(alias)
            position = match.end()
        return "".join(output)

    def decode(reference: str, current_sheet: str) -> tuple[str, str]:
        alias = aliases.get(reference.upper())
        if alias:
            return alias
        return current_sheet, reference.upper()

    def calculate(sheet_name: str, address: str) -> dict[str, Any]:
        sheet = sheet_by_name[sheet_name.casefold()]
        cells = cells_by_sheet[sheet.name.casefold()]
        cell = cells.get(address.upper())
        if cell is None:
            return {"type": "blank", "value": None}
        if cell.formula is None:
            return cell.value or {"type": "blank", "value": None}
        key = (sheet.name.casefold(), address.upper())
        sheet_results = results.setdefault(sheet.name, {})
        if address.upper() in sheet_results:
            return sheet_results[address.upper()]
        if key in active:
            raise FormulaError("#CIRCULAR!")
        if len(active) >= max_depth:
            raise FormulaError("#NUM! calculation depth limit exceeded")
        active.add(key)
        try:
            expression = cell.formula.expression[1:] if cell.formula.expression.startswith("=") else cell.formula.expression
            expression = rewrite(expression, sheet.name, address.upper())

            def resolve(reference: str):
                if ":" in reference:
                    first, last = reference.split(":", 1)
                    first_sheet, first_address = decode(first, sheet.name)
                    last_alias = aliases.get(last.upper())
                    last_sheet, last_address = last_alias if last_alias else (first_sheet, last.upper())
                    if first_sheet.casefold() != last_sheet.casefold():
                        raise FormulaError("cross-sheet ranges must use one worksheet")
                    a = _CELL_ADDRESS.fullmatch(first_address)
                    b = _CELL_ADDRESS.fullmatch(last_address)
                    if not a or not b:
                        raise FormulaError(f"invalid range: {reference}")
                    r1, r2 = int(a.group(2)), int(b.group(2))
                    c1, c2 = _col(a.group(1)), _col(b.group(1))
                    if r2 < r1 or c2 < c1 or (r2-r1+1)*(c2-c1+1) > max_range_cells:
                        raise FormulaError("range is reversed or exceeds the configured cell limit")
                    rows = []
                    for row in range(r1, r2 + 1):
                        values = []
                        for col in range(c1, c2 + 1):
                            item = calculate(first_sheet, f"{_letters(col)}{row}")
                            if item.get("type") == "error":
                                raise FormulaError(str(item.get("value")))
                            values.append(item.get("value"))
                        rows.append(tuple(values))
                    return RangeValue(tuple(rows))
                if reference.upper() in structured_aliases:
                    return structured_aliases[reference.upper()]
                target_sheet, target_address = decode(reference, sheet.name)
                if _CELL_ADDRESS.fullmatch(target_address):
                    value = calculate(target_sheet, target_address)
                    if value.get("type") == "error":
                        raise FormulaError(str(value.get("value")))
                    return value.get("value")
                local_index = sheet_index[sheet.name.casefold()]
                candidates = [item for item in defined_names
                              if str(item.get("name", "")).casefold() == reference.casefold()
                              and item.get("local_sheet_id") in (None, local_index)]
                if not candidates:
                    raise FormulaError(f"unknown name or invalid reference: {reference}")
                selected = next((item for item in candidates
                                 if item.get("local_sheet_id") == local_index), candidates[0])
                name_key = (sheet.name.casefold(), str(selected.get("name", "")).casefold())
                if name_key in active_names:
                    raise FormulaError("#CIRCULAR! defined name")
                if len(active) + len(active_names) >= max_depth:
                    raise FormulaError("#NUM! calculation depth limit exceeded")
                active_names.add(name_key)
                try:
                    target = str(selected.get("attr_text", "")).strip()
                    if not target:
                        raise FormulaError("#NAME?")
                    target = target[1:] if target.startswith("=") else target
                    target = rewrite(target, sheet.name, address.upper())
                    return _Parser(target, resolve).parse()
                finally:
                    active_names.discard(name_key)

            value = _Parser(expression, resolve).parse()
            result = _formula_typed(value)
        except (FormulaError, ArithmeticError, ValueError, TypeError) as exc:
            result = {"type": "error", "value": str(exc) if str(exc).startswith("#") else "#VALUE!"}
        finally:
            active.discard(key)
        results.setdefault(sheet.name, {})[address.upper()] = result
        if overwrite_cached:
            cell.formula.cached_value = result
        return result

    for sheet in workbook.sheets:
        for cell in sorted(sheet.cells, key=lambda item: _address_sort_key(item.address)):
            if cell.formula is not None:
                calculate(sheet.name, cell.address)
    return results


def _formula_typed(value: Any) -> dict[str, Any]:
    import datetime as dt
    if isinstance(value, bool):
        kind = "boolean"
    elif isinstance(value, (int, float)):
        kind = "number"
    elif isinstance(value, dt.datetime):
        kind, value = "datetime", value.isoformat()
    elif isinstance(value, dt.date):
        kind, value = "date", value.isoformat()
    elif isinstance(value, dt.time):
        kind, value = "time", value.isoformat()
    else:
        kind = "string"
    return {"type": kind, "value": value}
