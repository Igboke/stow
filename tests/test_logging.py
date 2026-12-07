from __future__ import annotations

import logging
from pathlib import Path

import pytest

from stow.logging import normalize_level, setup_logging


@pytest.mark.parametrize("value", ["debug", "INFO", " warning ", "Error", "CRITICAL"])
def test_normalize_level(value: str) -> None:
    assert normalize_level(value) == value.strip().upper()


def test_normalize_level_rejects_unknown() -> None:
    with pytest.raises(ValueError):
        normalize_level("verbose")


def test_setup_logging_sets_root_and_ytdlp_levels() -> None:
    root = logging.getLogger()
    previous_level = root.level
    previous_handlers = list(root.handlers)
    try:
        setup_logging("debug")
        assert root.level == logging.DEBUG
        assert logging.getLogger("yt_dlp").level == logging.WARNING
    finally:
        root.handlers[:] = previous_handlers
        root.setLevel(previous_level)


def test_setup_logging_keeps_handlers_it_did_not_create(tmp_path: Path) -> None:
    """The desktop entrypoint's file handler must survive create_app's setup."""
    root = logging.getLogger()
    previous_level = root.level
    previous_handlers = list(root.handlers)
    log_file = tmp_path / "stow.log"
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    try:
        root.addHandler(file_handler)
        setup_logging("INFO")
        # create_app calls setup_logging again; the teardown log must still land
        # in the file, not just stderr.
        setup_logging("DEBUG")
        assert file_handler in root.handlers
        logging.getLogger("stow.test").info("event=cookie.check")
        file_handler.flush()
        assert "event=cookie.check" in log_file.read_text(encoding="utf-8")
        # Repeated setup replaces Stow's own handler instead of stacking them.
        stow_handlers = [h for h in root.handlers if getattr(h, "_stow_handler", False)]
        assert len(stow_handlers) == 1
    finally:
        root.handlers[:] = previous_handlers
        root.setLevel(previous_level)
        file_handler.close()
