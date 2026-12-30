"""Command line entry point for VendorBoundary."""

from __future__ import annotations

import argparse
import json
import sys

from ._input import InputError, read_json
from .core import assess


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Review supplied vendor records and attestations offline."
    )
    parser.add_argument("policy", help="trusted policy JSON file")
    parser.add_argument("inventory", help="inventory and attestation JSON file")
    parser.add_argument(
        "--as-of", required=True, help="review as of this date (YYYY-MM-DD)"
    )
    args = parser.parse_args(argv)
    try:
        report = assess(
            read_json(args.policy), read_json(args.inventory), as_of=args.as_of
        )
    except InputError as exc:
        print(f"invalid input: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "satisfied" else 1
