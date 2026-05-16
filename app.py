#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys

from grantdash.db import ensure_db
from grantdash.refresh import refresh_sources
from grantdash.server import run_server


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="grantdash")
    sub = parser.add_subparsers(dest="cmd", required=True)

    serve = sub.add_parser("serve", help="Run local web server")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("GRANTDASH_PORT", "8765")),
    )

    refresh = sub.add_parser("refresh", help="Fetch and store calls")
    refresh.add_argument(
        "--source",
        action="append",
        choices=["ffg", "eu", "fwf", "vw", "thyssen"],
        help="Repeatable. Defaults to all.",
    )
    refresh.add_argument(
        "--max-pages",
        type=int,
        default=3,
        help="Max pages to scan per source. Use 0 for 'until exhausted' (may be slow).",
    )

    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = _parse_args(argv)

    db_path = os.environ.get("GRANTDASH_DB_PATH", "./data/grants.db")
    ensure_db(db_path)

    if args.cmd == "serve":
        run_server(host=args.host, port=args.port, db_path=db_path)
        return 0

    if args.cmd == "refresh":
        sources = args.source or ["ffg", "eu", "fwf", "vw", "thyssen"]
        refresh_sources(
            db_path=db_path,
            sources=sources,
            max_pages=args.max_pages,
        )
        return 0

    raise AssertionError(f"Unknown cmd: {args.cmd}")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
