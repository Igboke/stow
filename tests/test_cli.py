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


def test_parser_accepts_serve_command() -> None:
    args = build_parser().parse_args(["serve", "--host", "0.0.0.0", "--port", "9999"])
    assert args.command == "serve"
    assert args.host == "0.0.0.0"
    assert args.port == 9999


def test_serve_command_builds_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    import stow.web.serve as serve_module

    calls = []
    monkeypatch.setattr(serve_module, "serve", lambda config: calls.append(config))
    monkeypatch.setenv("STOW_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("STOW_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    monkeypatch.setenv("STOW_PORT", "8099")
    monkeypatch.setenv("STOW_LOG_LEVEL", "WARNING")

    assert main(["serve", "--host", "127.0.0.2", "--port", "9001"]) == 0
    assert len(calls) == 1
    assert calls[0].host == "127.0.0.2"
    assert calls[0].port == 9001
    assert calls[0].data_dir == tmp_path / "data"


def test_serve_command_reports_config_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("STOW_HOST", "0.0.0.0")
    monkeypatch.delenv("STOW_TOKEN", raising=False)
    assert main(["serve"]) == 2
    assert "STOW_TOKEN" in capsys.readouterr().err


def test_parser_rejects_unknown_flags() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--nope"])
