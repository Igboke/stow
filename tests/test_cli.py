from __future__ import annotations

import pytest

from stow import __version__
from stow.cli import build_parser, main


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert f"stow {__version__}" in capsys.readouterr().out


def test_no_arguments_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "usage: stow" in out
    assert "local-first" in out


def test_parser_rejects_unknown_flags() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--nope"])
