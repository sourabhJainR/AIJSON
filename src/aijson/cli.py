from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .codec import loads
from .converters import (
    convert, from_csv, from_json, from_ndjson, from_toon, from_xml, from_xlsx, from_yaml,
)
from .token_selection import select_format
from .workbook import Workbook
from .workbook_xlsx import from_xlsx as read_workbook_xlsx, to_xlsx as write_workbook_xlsx


def main() -> int:
    parser = argparse.ArgumentParser(prog="aijson", description="Validate and convert AIJSON data")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("validate", help="parse an AIJSON stream and optionally validate its schema")
    check.add_argument("input")
    conv = sub.add_parser("convert", help="convert between csv, json, xml, xlsx, yaml, ndjson, toon and aijson")
    conv.add_argument("input")
    conv.add_argument("--from", dest="source_format", required=True)
    conv.add_argument("--to", dest="target_format", required=True)
    conv.add_argument("-o", "--output")
    conv.add_argument("--mode", choices=("standard", "compact"), default="standard",
                      help="compact uses minified JSON or tab-delimited TOON where supported")

    choose = sub.add_parser(
        "select-format",
        help="choose the lowest-token compact JSON, TOON, or NDJSON representation",
    )
    choose.add_argument("input")
    choose.add_argument("--from", dest="source_format", required=True,
                        choices=("aijson", "csv", "json", "xml", "xlsx", "yaml", "ndjson", "toon"))
    choose.add_argument("--model", required=True, help="exact target model identifier")
    choose.add_argument("-o", "--output", help="write selected representation to this path")

    workbook = sub.add_parser("workbook", help="import and export full spreadsheet workbooks")
    workbook_actions = workbook.add_subparsers(dest="workbook_action", required=True)
    import_xlsx = workbook_actions.add_parser("import-xlsx", help="import an XLSX workbook as AIJSON workbook JSON")
    import_xlsx.add_argument("input")
    import_xlsx.add_argument("output")
    export_xlsx = workbook_actions.add_parser("export-xlsx", help="export AIJSON workbook JSON to XLSX")
    export_xlsx.add_argument("input")
    export_xlsx.add_argument("output")
    export_xlsx.add_argument("--strict", action="store_true",
                             help="fail rather than rebuild an edited workbook with unsupported package parts")

    args = parser.parse_args()
    try:
        if args.command == "workbook":
            if args.workbook_action == "import-xlsx":
                model, report = read_workbook_xlsx(args.input)
                Path(args.output).write_text(
                    json.dumps(model.to_dict(), ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            else:
                payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
                model = Workbook.from_dict(payload)
                report = write_workbook_xlsx(model, args.output, strict=args.strict)
            print(json.dumps(report.to_dict(), ensure_ascii=False), file=sys.stderr)
            return 0
        if args.command == "validate":
            document = loads(Path(args.input).read_text(encoding="utf-8"))
            from .validation import validate
            validate(document)
            print(f"Valid AIJSON: {len(document.records)} records")
            return 0
        if args.command == "select-format":
            readers = {
                "csv": from_csv, "json": from_json, "xml": from_xml, "xlsx": from_xlsx,
                "yaml": from_yaml, "ndjson": from_ndjson, "toon": from_toon,
            }
            document = (loads(Path(args.input).read_text(encoding="utf-8"))
                        if args.source_format == "aijson"
                        else readers[args.source_format](args.input))
            selection = select_format(document, args.model)
            if args.output:
                Path(args.output).write_text(selection.content, encoding="utf-8")
            else:
                sys.stdout.write(selection.content)
            print(json.dumps(selection.report(), ensure_ascii=False), file=sys.stderr)
            return 0
        result = convert(args.input, args.source_format, args.target_format,
                         args.output, mode=args.mode)
        if isinstance(result, str):
            sys.stdout.write(result)
        return 0
    except (ValueError, TypeError, OSError, ImportError) as exc:
        print(f"aijson: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
