from __future__ import annotations

import argparse
from collections.abc import Sequence

from stow import __version__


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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0
