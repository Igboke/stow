from __future__ import annotations

import logging
import sys

_VALID_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


def normalize_level(level: str) -> str:
    normalized = level.strip().upper()
    if normalized not in _VALID_LEVELS:
        allowed = ", ".join(sorted(_VALID_LEVELS))
        raise ValueError(f"Invalid log level {level!r}. Choose one of: {allowed}.")
    return normalized


def setup_logging(level: str = "INFO") -> None:
    """Configure process-wide logging once.

    Stow is a local app: logs go to stderr (and, in the standalone build, to
    a rotating file configured by the entrypoint). Keep this dependency-free.
    """
    normalized = normalize_level(level)
    logging.basicConfig(
        level=getattr(logging, normalized),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stderr,
        force=True,
    )
    # yt-dlp is chatty at INFO and its messages are not user-facing here.
    logging.getLogger("yt_dlp").setLevel(logging.WARNING)
