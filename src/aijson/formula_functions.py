"""Deterministic Excel-compatible scalar and range functions.

This module is deliberately isolated from I/O. Functions receive values already
resolved from the in-memory workbook and cannot access external resources.
"""
from __future__ import annotations

import datetime as dt
from copy import deepcopy
import math
import re
import statistics
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RangeValue:
    rows: tuple[tuple[Any, ...], ...]

    @property
    def flat(self) -> list[Any]:
        return [value for row in self.rows for value in row]

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def column_count(self) -> int:
        return max((len(row) for row in self.rows), default=0)


def flatten(args: list[Any]) -> list[Any]:
    result = []
    for arg in args:
        result.extend(arg.flat if isinstance(arg, RangeValue)
                      else arg if isinstance(arg, list) else [arg])
    return result


def _number(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("#VALUE!") from exc


def _date(value: Any) -> dt.date:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError) as exc:
        raise ValueError("#VALUE!") from exc


def _criterion(value: Any, criterion: Any) -> bool:
    if not isinstance(criterion, str):
        return value == criterion
    match = re.match(r"^(<=|>=|<>|=|<|>)(.*)$", criterion)
    operator, expected = (match.group(1), match.group(2)) if match else ("=", criterion)
    try:
        right = float(expected)
        left = float(value)
    except (TypeError, ValueError):
        left, right = str(value or "").casefold(), expected.casefold()
        if any(char in right for char in "*?"):
            pattern = "^" + re.escape(right).replace(r"\*", ".*").replace(r"\?", ".") + "$"
            equal = re.match(pattern, left) is not None
        else:
            equal = left == right
        comparisons = {"=": equal, "<>": not equal}
        return comparisons.get(operator, False)
    return {"=": left == right, "<>": left != right, "<": left < right,
            ">": left > right, "<=": left <= right, ">=": left >= right}[operator]


def _time(value: Any) -> dt.time:
    if isinstance(value, dt.datetime):
        return value.time()
    if isinstance(value, dt.time):
        return value
    raw = str(value)
    try:
        return dt.datetime.fromisoformat(raw.replace("Z", "+00:00")).time()
    except ValueError:
        return dt.time.fromisoformat(raw)


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _range_matrix(value: Any) -> list[list[Any]]:
    if isinstance(value, RangeValue):
        return [list(row) for row in value.rows]
    if isinstance(value, list):
        return [value]
    return [[value]]


def _supported() -> dict[str, str]:
    groups = {
        "logical": "AND OR NOT XOR IF IFERROR IFNA IFS SWITCH CHOOSE ISERROR ISERR ISNA TRUE FALSE",
        "math": "SUM AVERAGE MIN MAX COUNT COUNTA PRODUCT ABS ROUND ROUNDUP ROUNDDOWN INT MOD POWER SQRT SIGN TRUNC CEILING FLOOR EVEN ODD PI EXP LN LOG LOG10 SIN COS TAN ASIN ACOS ATAN DEGREES RADIANS",
        "text": "LEN LEFT RIGHT MID TRIM LOWER UPPER PROPER CONCAT CONCATENATE TEXTJOIN SUBSTITUTE FIND SEARCH EXACT REPT VALUE CLEAN",
        "date_time": "DATE YEAR MONTH DAY HOUR MINUTE SECOND TIME DATEVALUE EOMONTH WEEKDAY DAYS",
        "lookup_reference": "INDEX MATCH VLOOKUP HLOOKUP XLOOKUP LOOKUP",
        "statistical": "MEDIAN MODE.SNGL STDEV.S STDEV.P VAR.S VAR.P LARGE SMALL RANK.EQ PERCENTILE.INC QUARTILE.INC COUNTIF SUMIF AVERAGEIF",
        "information": "ISBLANK ISNUMBER ISTEXT ISLOGICAL ISERROR NA",
    }
    return {name: group for group, names in groups.items() for name in names.split()}


FUNCTION_REGISTRY = {
    name: {"group": group, "deterministic": True, "external_access": False}
    for name, group in _supported().items()
}


def formula_function_registry() -> dict[str, dict[str, Any]]:
    """Return a detached capability manifest for supported calculation functions."""
    return deepcopy(FUNCTION_REGISTRY)


def evaluate_function(name: str, args: list[Any]) -> Any:
    name = name.upper()
    values = flatten(args)
    numbers = [_number(value) for value in values
               if isinstance(value, (int, float)) and not isinstance(value, bool)]
    first = args[0] if args else None

    if name in {"SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA", "PRODUCT",
                "MEDIAN", "MODE.SNGL", "STDEV.S", "STDEV.P", "VAR.S", "VAR.P"}:
        if name == "SUM": return sum(numbers)
        if name == "AVERAGE":
            if not numbers: raise ValueError("#DIV/0!")
            return sum(numbers) / len(numbers)
        if name == "MIN": return min(numbers) if numbers else 0
        if name == "MAX": return max(numbers) if numbers else 0
        if name == "COUNT": return len(numbers)
        if name == "COUNTA": return sum(value is not None and value != "" for value in values)
        if name == "PRODUCT": return math.prod(numbers)
        if name == "MEDIAN":
            if not numbers: raise ValueError("#NUM!")
            return statistics.median(numbers)
        if name == "MODE.SNGL":
            try: return statistics.mode(numbers)
            except statistics.StatisticsError as exc: raise ValueError("#N/A") from exc
        if name in {"STDEV.S", "STDEV.P", "VAR.S", "VAR.P"}:
            if len(numbers) < (2 if name.endswith(".S") else 1): raise ValueError("#DIV/0!")
            if name.startswith("STDEV"): return statistics.stdev(numbers) if name.endswith(".S") else statistics.pstdev(numbers)
            return statistics.variance(numbers) if name.endswith(".S") else statistics.pvariance(numbers)

    if name in {"ABS", "ROUND", "ROUNDUP", "ROUNDDOWN", "INT", "MOD", "POWER",
                "SQRT", "SIGN", "TRUNC", "CEILING", "FLOOR", "EVEN", "ODD",
                "PI", "EXP", "LN", "LOG", "LOG10", "SIN", "COS", "TAN",
                "ASIN", "ACOS", "ATAN", "DEGREES", "RADIANS"}:
        a = _number(args[0]) if args else 0
        b = _number(args[1]) if len(args) > 1 else 0
        if name == "ABS": return abs(a)
        if name == "ROUND": return round(a, int(b))
        if name == "ROUNDUP": return math.copysign(math.ceil(abs(a) * 10**int(b)) / 10**int(b), a)
        if name == "ROUNDDOWN": return math.copysign(math.floor(abs(a) * 10**int(b)) / 10**int(b), a)
        if name == "INT": return math.floor(a)
        if name == "MOD":
            if b == 0: raise ValueError("#DIV/0!")
            return a - b * math.floor(a / b)
        if name == "POWER": return a ** b
        if name == "SQRT":
            if a < 0: raise ValueError("#NUM!")
            return math.sqrt(a)
        if name == "SIGN": return (a > 0) - (a < 0)
        if name == "TRUNC": return math.trunc(a) if len(args) == 1 else math.trunc(a * 10**int(b)) / 10**int(b)
        if name == "CEILING": return math.ceil(a / (b or 1)) * (b or 1)
        if name == "FLOOR": return math.floor(a / (b or 1)) * (b or 1)
        if name == "EVEN": return math.copysign(math.ceil(abs(a) / 2) * 2, a)
        if name == "ODD": return math.copysign(math.floor(abs(a) / 2) * 2 + 1, a)
        if name == "PI": return math.pi
        if name == "EXP": return math.exp(a)
        if name == "LN":
            if a <= 0: raise ValueError("#NUM!")
            return math.log(a)
        if name == "LOG":
            base = b or 10
            if a <= 0 or base <= 0 or base == 1: raise ValueError("#NUM!")
            return math.log(a, base)
        if name == "LOG10":
            if a <= 0: raise ValueError("#NUM!")
            return math.log10(a)
        if name == "SIN": return math.sin(a)
        if name == "COS": return math.cos(a)
        if name == "TAN": return math.tan(a)
        if name == "ASIN": return math.asin(a)
        if name == "ACOS": return math.acos(a)
        if name == "ATAN": return math.atan(a)
        if name == "DEGREES": return math.degrees(a)
        if name == "RADIANS": return math.radians(a)

    if name in {"LEN", "LEFT", "RIGHT", "MID", "TRIM", "LOWER", "UPPER",
                "PROPER", "CONCAT", "CONCATENATE", "TEXTJOIN", "SUBSTITUTE",
                "FIND", "SEARCH", "EXACT", "REPT", "VALUE", "CLEAN"}:
        text = _text(first)
        if name == "LEN": return len(text)
        if name == "LEFT": return text[:int(_number(args[1]))] if len(args) > 1 else text[:1]
        if name == "RIGHT": return text[-int(_number(args[1])):] if len(args) > 1 else text[-1:]
        if name == "MID": return text[int(_number(args[1]))-1:int(_number(args[1]))-1+int(_number(args[2]))]
        if name == "TRIM": return " ".join(text.split())
        if name == "LOWER": return text.lower()
        if name == "UPPER": return text.upper()
        if name == "PROPER": return text.title()
        if name in {"CONCAT", "CONCATENATE"}: return "".join(_text(value) for value in values)
        if name == "TEXTJOIN":
            delimiter = _text(args[0]); ignore_empty = bool(args[1])
            parts = [_text(value) for value in flatten(args[2:])]
            if ignore_empty: parts = [part for part in parts if part]
            return delimiter.join(parts)
        if name == "SUBSTITUTE":
            old, new = _text(args[1]), _text(args[2])
            return text.replace(old, new) if len(args) < 4 else text.replace(old, new, int(_number(args[3])))
        if name in {"FIND", "SEARCH"}:
            needle, haystack = _text(args[0]), _text(args[1])
            start = int(_number(args[2]))-1 if len(args) > 2 else 0
            index = (haystack.lower().find(needle.lower(), start) if name == "SEARCH"
                     else haystack.find(needle, start))
            if index < 0: raise ValueError("#VALUE!")
            return index + 1
        if name == "EXACT": return _text(args[0]) == _text(args[1])
        if name == "REPT":
            count = int(_number(args[1]))
            if count < 0 or len(text) * count > 32767: raise ValueError("#VALUE!")
            return text * count
        if name == "VALUE": return _number(text)
        if name == "CLEAN": return "".join(char for char in text if ord(char) >= 32)

    if name in {"DATE", "YEAR", "MONTH", "DAY", "HOUR", "MINUTE", "SECOND",
                "TIME", "DATEVALUE", "EOMONTH", "WEEKDAY", "DAYS"}:
        if name == "DATE":
            year, month, day = map(lambda x: int(_number(x)), args[:3])
            year = year + 1900 if year < 1900 else year
            normalized_year = year + (month - 1) // 12
            normalized_month = (month - 1) % 12 + 1
            return dt.date(normalized_year, normalized_month, 1) + dt.timedelta(days=day - 1)
        if name == "DATEVALUE": return _date(first)
        if name in {"YEAR", "MONTH", "DAY"}:
            value = _date(first)
            return {"YEAR": value.year, "MONTH": value.month, "DAY": value.day}[name]
        if name in {"HOUR", "MINUTE", "SECOND"}:
            value = _time(first)
            return {"HOUR": value.hour, "MINUTE": value.minute, "SECOND": value.second}[name]
        if name == "TIME":
            seconds = int(_number(args[0]))*3600 + int(_number(args[1]))*60 + int(_number(args[2]))
            return (seconds % 86400) / 86400
        if name == "EOMONTH":
            date = _date(args[0]); offset = int(_number(args[1]))
            month = date.month - 1 + offset
            year = date.year + month // 12
            month = month % 12 + 1
            next_month = dt.date(year + (month == 12), month % 12 + 1 if month < 12 else 1, 1)
            return next_month - dt.timedelta(days=1)
        if name == "WEEKDAY":
            date = _date(first); kind = int(_number(args[1])) if len(args) > 1 else 1
            if kind == 2: return date.weekday() + 1
            if kind == 3: return date.weekday()
            if kind == 1: return (date.weekday() + 1) % 7 + 1
            raise ValueError("#NUM!")
        if name == "DAYS": return (_date(args[0]) - _date(args[1])).days

    if name in {"INDEX", "MATCH", "VLOOKUP", "HLOOKUP", "XLOOKUP"}:
        if name == "MATCH":
            needle, haystack = args[0], flatten([args[1]])
            mode = int(_number(args[2])) if len(args) > 2 else 0
            for index, value in enumerate(haystack, 1):
                if _criterion(value, needle): return index
            if mode != 0:
                eligible = [(index, value) for index, value in enumerate(haystack, 1)
                            if isinstance(value, (int, float)) and isinstance(needle, (int, float))
                            and (value <= needle if mode > 0 else value >= needle)]
                if eligible: return eligible[-1 if mode > 0 else 0][0]
            raise ValueError("#N/A")
        if name == "INDEX":
            matrix = _range_matrix(args[0]); row = int(_number(args[1]))
            col = int(_number(args[2])) if len(args) > 2 else 1
            if row == 0 and col == 0: return RangeValue(tuple(tuple(line) for line in matrix))
            if row == 0:
                if col < 1 or any(col > len(line) for line in matrix): raise ValueError("#REF!")
                return [line[col-1] for line in matrix]
            if col == 0:
                if row < 1 or row > len(matrix): raise ValueError("#REF!")
                return list(matrix[row-1])
            if row < 1 or col < 1 or row > len(matrix) or col > len(matrix[row-1]): raise ValueError("#REF!")
            return matrix[row-1][col-1]
        if name in {"VLOOKUP", "HLOOKUP"}:
            needle, matrix = args[0], _range_matrix(args[1])
            index = int(_number(args[2])) - 1
            approximate = bool(args[3]) if len(args) > 3 else True
            if name == "VLOOKUP":
                if index < 0 or any(index >= len(row) for row in matrix): raise ValueError("#REF!")
                for row in matrix:
                    if _criterion(row[0], needle): return row[index]
                if approximate:
                    eligible = [row for row in matrix if row and row[0] <= needle]
                    if eligible: return eligible[-1][index]
            else:
                if not matrix or index < 0 or index >= len(matrix): raise ValueError("#REF!")
                for col, value in enumerate(matrix[0]):
                    if _criterion(value, needle): return matrix[index][col]
                if approximate:
                    eligible = [col for col, value in enumerate(matrix[0]) if value <= needle]
                    if eligible: return matrix[index][eligible[-1]]
            raise ValueError("#N/A")
        if name == "XLOOKUP":
            needle, lookup, result = args[:3]
            lookup_values = flatten([lookup]); result_values = flatten([result])
            if len(args) > 3 and args[3] is not None:
                fallback = args[3]
            else:
                fallback = None
            match_mode = int(_number(args[4])) if len(args) > 4 else 0
            search_mode = int(_number(args[5])) if len(args) > 5 else 1
            if match_mode not in {-1, 0, 1, 2} or search_mode not in {-1, 1}:
                raise ValueError("#VALUE!")
            indices = range(len(lookup_values)-1, -1, -1) if search_mode == -1 else range(len(lookup_values))
            for index in indices:
                value = lookup_values[index]
                exact = value == needle
                if match_mode == 2 and isinstance(value, str) and isinstance(needle, str):
                    exact = re.fullmatch("^" + re.escape(needle).replace(r"\*", ".*").replace(r"\?", ".") + "$", value) is not None
                if exact and index < len(result_values): return result_values[index]
            if match_mode in {-1, 1}:
                eligible = [(index, value) for index, value in enumerate(lookup_values)
                            if (value < needle if match_mode == -1 else value > needle)]
                if eligible:
                    chosen = max(eligible, key=lambda pair: pair[1]) if match_mode == -1 else min(eligible, key=lambda pair: pair[1])
                    if chosen[0] < len(result_values): return result_values[chosen[0]]
            if len(args) > 3: return fallback
            raise ValueError("#N/A")
        if name == "LOOKUP":
            needle, lookup = args[:2]
            result = args[2] if len(args) > 2 else lookup
            lookup_values, result_values = flatten([lookup]), flatten([result])
            eligible = [(index, value) for index, value in enumerate(lookup_values)
                        if value <= needle and index < len(result_values)]
            if not eligible: raise ValueError("#N/A")
            return result_values[eligible[-1][0]]

    if name in {"COUNTIFS", "SUMIFS", "AVERAGEIFS"}:
        if name == "COUNTIFS":
            if len(args) < 2 or len(args) % 2: raise ValueError("#VALUE!")
            criteria_pairs = list(zip(args[::2], args[1::2]))
            ranges = [flatten([item[0]]) for item in criteria_pairs]
            if len({len(items) for items in ranges}) > 1: raise ValueError("#VALUE!")
            return sum(all(_criterion(items[index], pair[1])
                           for items, pair in zip(ranges, criteria_pairs))
                       for index in range(len(ranges[0])))
        if len(args) < 3 or len(args[1:]) % 2: raise ValueError("#VALUE!")
        sum_values = flatten([args[0]])
        criteria_pairs = list(zip(args[1::2], args[2::2]))
        ranges = [flatten([item[0]]) for item in criteria_pairs]
        if len({len(items) for items in ranges + [sum_values]}) > 1: raise ValueError("#VALUE!")
        selected = [sum_values[index] for index in range(len(sum_values))
                    if all(_criterion(items[index], pair[1])
                           for items, pair in zip(ranges, criteria_pairs))]
        numeric = [_number(value) for value in selected
                   if isinstance(value, (int, float)) and not isinstance(value, bool)]
        if name == "SUMIFS": return sum(numeric)
        if not numeric: raise ValueError("#DIV/0!")
        return sum(numeric) / len(numeric)

    if name in {"COUNTIF", "SUMIF", "AVERAGEIF"}:
        criteria_values = flatten([args[0]])
        criterion = args[1]
        target_values = flatten([args[2]]) if len(args) > 2 else criteria_values
        selected = [target_values[index] for index, value in enumerate(criteria_values)
                    if _criterion(value, criterion) and index < len(target_values)]
        if name == "COUNTIF": return len(selected)
        selected_numbers = [_number(value) for value in selected if isinstance(value, (int, float))]
        if name == "SUMIF": return sum(selected_numbers)
        if not selected_numbers: raise ValueError("#DIV/0!")
        return sum(selected_numbers) / len(selected_numbers)

    if name in {"LARGE", "SMALL", "RANK.EQ", "PERCENTILE.INC", "QUARTILE.INC"}:
        sorted_values = sorted(_number(value) for value in values
                               if isinstance(value, (int, float)) and not isinstance(value, bool))
        if not sorted_values: raise ValueError("#NUM!")
        if name in {"LARGE", "SMALL"}:
            rank = int(_number(args[1]))
            if rank < 1 or rank > len(sorted_values): raise ValueError("#NUM!")
            return sorted_values[-rank] if name == "LARGE" else sorted_values[rank-1]
        if name == "RANK.EQ":
            rank = sum(value > _number(args[0]) for value in sorted_values) + 1
            return rank
        if name == "PERCENTILE.INC":
            k = _number(args[1])
            if not 0 <= k <= 1: raise ValueError("#NUM!")
            position = (len(sorted_values)-1)*k
            low = math.floor(position); high = math.ceil(position)
            return sorted_values[low] + (sorted_values[high]-sorted_values[low])*(position-low)
        if name == "QUARTILE.INC":
            quart = int(_number(args[1]))
            if not 0 <= quart <= 4: raise ValueError("#NUM!")
            return evaluate_function("PERCENTILE.INC", [args[0], quart/4])

    if name == "IF":
        if len(args) not in {2, 3}: raise ValueError("#VALUE!")
        return args[1] if args[0] else args[2] if len(args) == 3 else False
    if name == "IFS":
        if len(args) < 2 or len(args) % 2: raise ValueError("#VALUE!")
        for condition, result in zip(args[::2], args[1::2]):
            if bool(condition): return result
        raise ValueError("#N/A")
    if name == "SWITCH":
        if len(args) < 3: raise ValueError("#VALUE!")
        expression = args[0]
        for index in range(1, len(args)-1, 2):
            if expression == args[index]: return args[index+1]
        if len(args) % 2 == 0: return args[-1]
        raise ValueError("#N/A")
    if name == "CHOOSE":
        if len(args) < 2: raise ValueError("#VALUE!")
        index = int(_number(args[0]))
        if index < 1 or index >= len(args): raise ValueError("#VALUE!")
        return args[index]
    if name == "AND": return all(bool(value) for value in values)
    if name == "OR": return any(bool(value) for value in values)
    if name == "NOT": return not bool(first)
    if name == "XOR": return sum(bool(value) for value in values) % 2 == 1
    if name == "TRUE": return True
    if name == "FALSE": return False
    if name == "ISBLANK": return first is None or first == ""
    if name == "ISNUMBER": return isinstance(first, (int, float)) and not isinstance(first, bool)
    if name == "ISTEXT": return isinstance(first, str)
    if name == "ISLOGICAL": return isinstance(first, bool)
    if name == "ISERROR": return isinstance(first, dict) and first.get("type") == "error"
    if name == "NA": raise ValueError("#N/A")
    raise ValueError(f"unsupported function: {name}")
