from __future__ import annotations

import logging
import sys

_VALID_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
_STOW_HANDLER_ATTR = "_stow_handler"


def normalize_level(level: str) -> str:
    normalized = level.strip().upper()
    if normalized not in _VALID_LEVELS:
        allowed = ", ".join(sorted(_VALID_LEVELS))
        raise ValueError(f"Invalid log level {level!r}. Choose one of: {allowed}.")
    return normalized


def setup_logging(level: str = "INFO") -> None:
    """Configure process-wide logging.

    Only handlers installed by this function are replaced. Other handlers are
    left alone on purpose: the desktop entrypoint adds a rotating file handler
    before building the app, and ``create_app`` calls this function again. A
    ``basicConfig(force=True)`` here used to delete that file handler, which
    made the standalone app's ``stow.log`` go silent after startup.

    Stow is a local app: logs go to stderr (and, in the standalone build, to
    the rotating file configured by the entrypoint). Keep this dependency-free.
    """
    normalized = normalize_level(level)
    root = logging.getLogger()
    root.setLevel(getattr(logging, normalized))

    for handler in list(root.handlers):
        if getattr(handler, _STOW_HANDLER_ATTR, False):
            root.removeHandler(handler)
            handler.close()

    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    setattr(stream, _STOW_HANDLER_ATTR, True)
    root.addHandler(stream)

    # yt-dlp is chatty at INFO and its messages are not user-facing here.
    logging.getLogger("yt_dlp").setLevel(logging.WARNING)
