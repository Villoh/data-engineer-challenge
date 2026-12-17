"""Command dispatcher for `python -m retail`. Each handler module exposes `run(args) -> int`."""

from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import date

Handler = Callable[[argparse.Namespace], int]

_MODULES = {
    "deploy": "retail.entrypoints.pipeline",
    "backfill": "retail.entrypoints.pipeline",
    "run-day": "retail.entrypoints.pipeline",
    "stream": "retail.entrypoints.stream",
    "reconcile": "retail.entrypoints.reconcile",
    "api": "retail.entrypoints.api",
    "mcp": "retail.entrypoints.mcp",
}


def _iso_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid date {text!r}, expected YYYY-MM-DD") from None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="retail")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("deploy", help="create or update the Snowflake objects (idempotent)")
    backfill = sub.add_parser("backfill", help="integrate everything published up to --to")
    backfill.add_argument("--from", dest="from_", type=_iso_date, required=True)
    backfill.add_argument("--to", type=_iso_date, required=True)
    run_day = sub.add_parser("run-day", help="integrate everything published up to --date (included)")
    run_day.add_argument("--date", type=_iso_date, required=True)
    sub.add_parser("stream", help="enrich tickets into sales.enriched")
    reconcile = sub.add_parser(
        "reconcile", help="compare the view, sales.enriched and the control totals (read-only)"
    )
    reconcile.add_argument(
        "--settle-days", type=int, default=6, help="days newer than as_of minus this are 'settling'"
    )
    sub.add_parser("api", help="serve the KPI API on :5000")
    sub.add_parser("mcp", help="serve the KPIs as an MCP server on :7000/mcp")
    return parser


def _load_handler(command: str) -> Handler | None:
    module = _MODULES[command]
    try:
        return importlib.import_module(module).run
    except ModuleNotFoundError as e:
        if e.name == module:
            return None
        raise


def main(argv: Sequence[str] | None = None, handlers: Mapping[str, Handler] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "backfill" and args.from_ > args.to:
        parser.error("--from must not be after --to")
    handler = handlers.get(args.command) if handlers is not None else _load_handler(args.command)
    if handler is None:
        print(f"retail: command '{args.command}' is not implemented yet", file=sys.stderr)
        return 2
    return handler(args)
