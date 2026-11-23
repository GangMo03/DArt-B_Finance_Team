"""Read OpenDART agent records from the bundled dataset."""

import argparse
import gzip
from itertools import islice
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parent


def iter_filings():
    """Yield one record per receipt number, in receipt-number order."""
    with gzip.open(ROOT / "results" / "agent_input.jsonl.gz", "rt", encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", help="14-digit OpenDART receipt number")
    parser.add_argument("--family", help="parser_family code")
    parser.add_argument("--subtype", help="event_subtype within the selected family")
    parser.add_argument("--company", help="exact company name in the dataset")
    parser.add_argument("--field", help="require a particular extracted field_id")
    parser.add_argument("--parsed-only", action="store_true")
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()
    if args.receipt and not re.fullmatch(r"[0-9]{14}", args.receipt):
        parser.error("--receipt requires 14 digits")
    if args.subtype and not args.family:
        parser.error("--subtype requires --family")
    if args.limit < 1:
        parser.error("--limit must be positive")
    if not any((args.receipt, args.family, args.company, args.field)):
        parser.error("provide --receipt, --family, --company, or --field")
    filters = {
        "rcept_no": args.receipt,
        "parser_family": args.family.upper() if args.family else None,
        "event_subtype": args.subtype,
        "company": args.company,
        "parse_status": "parsed" if args.parsed_only else None,
    }
    active_filters = {key: value for key, value in filters.items() if value is not None}
    matches = (
        row for row in iter_filings()
        if all(row[key] == value for key, value in active_filters.items())
        and (not args.field or any(field["field_id"] == args.field for field in row["fields"]))
    )
    count = 0
    for row in islice(matches, 1 if args.receipt else args.limit):
        print(json.dumps(row, ensure_ascii=False))
        count += 1
    if not count:
        print("No matching filing.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
