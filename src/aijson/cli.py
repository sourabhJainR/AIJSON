from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .codec import loads
from .converters import convert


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
    args = parser.parse_args()
    try:
        if args.command == "validate":
            document = loads(Path(args.input).read_text(encoding="utf-8"))
            from .validation import validate
            validate(document)
            print(f"Valid AIJSON: {len(document.records)} records")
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
