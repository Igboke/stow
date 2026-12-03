from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import replace

from stow import __version__
from stow.config import Config
from stow.domain.errors import ConfigError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stow",
        description="A local-first YouTube video and playlist downloader.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"stow {__version__}",
    )

    commands = parser.add_subparsers(dest="command", metavar="command")
    serve_parser = commands.add_parser("serve", help="Start the local web app.")
    serve_parser.add_argument("--host", help="Bind address (default: 127.0.0.1).")
    serve_parser.add_argument("--port", type=int, help="Port (default: 8080).")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command != "serve":
        parser.print_help()
        return 0

    try:
        config = Config.from_env()
        if args.host:
            config = replace(config, host=args.host)
        if args.port is not None:
            config = replace(config, port=args.port)
    except ConfigError as exc:
        print(f"stow: {exc.message}", file=sys.stderr)
        return 2

    from stow.web.serve import serve

    serve(config)
    return 0
