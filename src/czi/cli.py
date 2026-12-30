import argparse
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys

from . import NAME, VERSION
from .collection import refresh
from .config import Paths, Preferences
from .reports import archive, export_period, export_report, import_report
from .store import Database
from .timekeeping import iso_day, now_utc, stamp


def _day(value):
    parsed = iso_day(value)
    if parsed is None:
        raise argparse.ArgumentTypeError("Expected YYYY-MM-DD")
    return parsed


def _parser():
    parser = argparse.ArgumentParser(prog="czi", description=f"{NAME} (CZI)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    subs = parser.add_subparsers(dest="command")
    subs.add_parser("gui", help="Open the native Front Page (default)")
    web = subs.add_parser("web", help="Serve the read-only browser edition on loopback")
    web.add_argument("--port", type=int, default=8765, help="Loopback HTTP port (default: 8765)")
    fetch = subs.add_parser("refresh", help="Collect configured public sources")
    fetch.add_argument("--scheduled", action="store_true", help="Use the most recent scheduled 09:30 Central slot")
    subs.add_parser("status", help="Show last collection and source health as JSON")
    subs.add_parser("check", help="Check SQLite and foreign-key integrity")
    backup = subs.add_parser("backup", help="Create a consistent SQLite backup without overwriting a file")
    backup.add_argument("output", type=Path)
    imports = subs.add_parser("import", help="Import immutable, unverified historical text")
    imports.add_argument("input", type=Path)
    imports.add_argument("--date", type=_day, required=True)
    imports.add_argument("--provenance", required=True)
    imports.add_argument("--format", choices=("markdown", "text", "json"), default="markdown")
    imports.add_argument("--corrects", type=int)
    index = subs.add_parser("archive", help="List report revision IDs")
    index.add_argument("--month", default="", metavar="YYYY-MM")
    export = subs.add_parser("export", help="Export one revision without overwriting a file")
    export.add_argument("revision", type=int)
    export.add_argument("output", type=Path)
    export.add_argument("--format", choices=("body", "original", "json"), default="body")
    period = subs.add_parser("export-period", help="Export the inclusive date range as CZI archive JSON")
    period.add_argument("--from", dest="start", type=_day, required=True)
    period.add_argument("--to", dest="end", type=_day, required=True)
    period.add_argument("output", type=Path)
    return parser


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    os.umask(0o077)
    paths = Paths.from_env()
    try:
        paths.prepare()
        store = Database(paths.database)
        action = args.command or "gui"
        if action == "gui":
            try:
                from .ui import run
            except ModuleNotFoundError as err:
                if err.name != "PySide6":
                    raise
                print("CZI desktop requires PySide6. See docs/OPERATION.md.", file=sys.stderr)
                return 2
            return run(paths, store, Preferences.load(paths.prefs))
        if action == "web":
            from .web_bridge import run_web
            return run_web(store, Preferences.load(paths.prefs), args.port)
        if action == "refresh":
            prefs = Preferences.load(paths.prefs)
            result = refresh(paths, store, prefs, trigger="timer" if args.scheduled else "manual")
            print(f"Collection {result.status} | run {result.run_id or '—'} | report revision {result.report_id or '—'}")
            for source, state, found, issue in result.sources:
                print(f"{source} · {state} · {found} normalized" + (f" · {issue}" if issue else ""))
            if result.status == "collection already running":
                # The other run may still fail. A failing exit makes the timer's service check again later.
                return 2 if args.scheduled else 0
            return (0 if result.status in {"complete", "scheduled slot already attempted", "not due"}
                    else 3 if result.status == "partial" else 2)
        if action == "status":
            print(json.dumps(store.health(), indent=2))
        elif action == "check":
            result = store.integrity()
            print("\n".join(result))
            return 0 if result == ("ok",) else 2
        elif action == "backup":
            store.backup(args.output)
            print("Consistent owner-only backup written.")
        elif action == "import":
            rid = import_report(store, args.input, args.date, args.provenance, args.format, stamp(now_utc()),
                                corrects=args.corrects)
            print(f"Report revision {rid} · imported claims are unverified")
        elif action == "archive":
            if args.month and (len(args.month) != 7 or iso_day(args.month + "-01") is None):
                raise ValueError("--month requires YYYY-MM")
            print(json.dumps(archive(store, month=args.month), indent=2))
        elif action == "export":
            export_report(store, args.revision, args.output, args.format)
            print("One report revision exported.")
        elif action == "export-period":
            total = export_period(store, args.start, args.end, args.output)
            print(f"{total} report revisions exported.")
        return 0
    except KeyboardInterrupt:
        print("CZI interrupted. Completed source transactions are retained.", file=sys.stderr)
        return 130
    except (OSError, ValueError, sqlite3.Error) as err:
        print(f"CZI could not complete this operation ({type(err).__name__}): {err}", file=sys.stderr)
        return 2
