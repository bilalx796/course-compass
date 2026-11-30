"""`python -m course_import fetch|load` (docs/spec.md, Course data import → Commands).

`fetch` is imported only inside its own branch, so `load` (which runs in the container at every
start) never loads any network code.
"""

from __future__ import annotations

import argparse
import logging
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m course_import")
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fetch", help="download course data into snapshot.json (laptop only)")
    f.add_argument("--subjects", help='comma-separated short names, e.g. "COMP SCI,MATH"')
    f.add_argument("--no-extras", action="store_true")
    f.add_argument("--max-requests", type=int)
    f.add_argument("--refresh", action="store_true", help="ignore the 7-day cache")
    f.add_argument("--dry-run", action="store_true", help="print the planned requests only")
    f.add_argument("--allow-shrink", action="store_true")
    sub.add_parser("load", help="copy the snapshot files into MySQL")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if args.command == "load":
        from app.db import get_engine
        from course_import.load import LoadError, run_load

        try:
            run_load(get_engine())
        except (LoadError, ValueError) as exc:
            print(f"course load failed: {exc}", file=sys.stderr)
            return 1
        return 0

    from course_import.client import FetchError, UWClient  # network code: fetch only
    from course_import.fetch import BASE, default_budget, plan, run_fetch

    requested = [s.strip() for s in args.subjects.split(",")] if args.subjects else None
    try:
        chosen, extras = plan(requested, args.no_extras, _data_dir())
    except FetchError as exc:
        print(f"fetch stopped: {exc}", file=sys.stderr)
        return 1
    budget = args.max_requests or default_budget(len(chosen), len(extras))
    if args.dry_run:
        print(f"GET {BASE}/aggregate")
        for s in chosen:
            print(f"POST {BASE}  subject {s['short']} ({s['enroll_code']}), pages 1.. as needed")
        for code in extras:
            print(f"POST {BASE}  extra code {code}")
        print(f"budget: {budget} attempts")
        return 0
    client = UWClient(max_requests=budget, refresh=args.refresh)
    try:
        summary = run_fetch(client, requested=requested, no_extras=args.no_extras,
                            allow_shrink=args.allow_shrink)
    except FetchError as exc:
        print("\n".join(client.log), file=sys.stderr)
        print(f"fetch stopped, snapshot.json not written: {exc}", file=sys.stderr)
        return 1
    finally:
        client.close()
    print("\n".join(summary.lines()))
    return 0


def _data_dir():  # noqa: ANN202
    from catalog import DATA_DIR

    return DATA_DIR


if __name__ == "__main__":
    sys.exit(main())
