from __future__ import annotations

import logging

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
