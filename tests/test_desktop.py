from __future__ import annotations

import io
import socket
import sys
from pathlib import Path

import pytest

from stow.config import Config
from stow.desktop import (
    PortUnavailable,
    _bundled_ffmpeg,
    _open_browser,
    _port_is_free,
    _show_error,
    _stow_is_running,
    _wait_for_health,
    choose_port,
    find_running_instance,
    main,
)
from stow.domain.errors import ConfigError


def make_config(tmp_path: Path) -> Config:
    return Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        log_level="WARNING",
    )


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_port_is_free_and_choose_port() -> None:
    port = free_port()
    assert _port_is_free("127.0.0.1", port) is True
    assert choose_port("127.0.0.1", port) == port


def test_choose_port_rejects_busy_port() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = int(sock.getsockname()[1])
        assert _port_is_free("127.0.0.1", port) is False
        with pytest.raises(PortUnavailable):
            choose_port("127.0.0.1", port)


def test_stow_is_running(monkeypatch: pytest.MonkeyPatch) -> None:
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(
        "stow.desktop.urllib.request.urlopen",
        lambda *args, **kwargs: Response(b'{"app":"stow"}'),
    )
    assert _stow_is_running("http://127.0.0.1:8080") is True

    monkeypatch.setattr(
        "stow.desktop.urllib.request.urlopen",
        lambda *args, **kwargs: Response(b'{"app":"other"}'),
    )
    assert _stow_is_running("http://127.0.0.1:8080") is False


def test_stow_is_running_handles_connection_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "stow.desktop.urllib.request.urlopen",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("no")),
    )
    assert _stow_is_running("http://127.0.0.1:8080") is False


def test_find_running_instance_scans_ports(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def fake_running(url: str) -> bool:
        seen.append(url)
        return url.endswith(":8082")

    monkeypatch.setattr("stow.desktop._stow_is_running", fake_running)
    assert find_running_instance("127.0.0.1", None) == "http://127.0.0.1:8082"
    assert len(seen) == 3

    seen.clear()
    assert find_running_instance("0.0.0.0", 8082) == "http://127.0.0.1:8082"
    assert seen == ["http://127.0.0.1:8082"]


def test_bundled_ffmpeg(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    assert _bundled_ffmpeg() is None

    name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    binary = tmp_path / name
    binary.write_bytes(b"x")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert _bundled_ffmpeg() == str(binary)


def test_open_browser_is_best_effort(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.delenv("STOW_NO_BROWSER", raising=False)
    monkeypatch.setattr("stow.desktop.webbrowser.open", lambda url: seen.append(url) or True)
    _open_browser("http://127.0.0.1:8080")
    assert seen == ["http://127.0.0.1:8080"]


def test_open_browser_can_be_suppressed(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.setenv("STOW_NO_BROWSER", "1")
    monkeypatch.setattr("stow.desktop.webbrowser.open", lambda url: seen.append(url) or True)
    _open_browser("http://127.0.0.1:8080")
    assert seen == []


def test_wait_for_health(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("stow.desktop._stow_is_running", lambda url: True)
    assert _wait_for_health("http://127.0.0.1:8080", timeout=0.1) is True

    monkeypatch.setattr("stow.desktop._stow_is_running", lambda url: False)
    assert _wait_for_health("http://127.0.0.1:8080", timeout=0.01) is False


def test_main_reports_config_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    messages: list[str] = []
    monkeypatch.setattr(
        "stow.desktop.Config.from_env",
        classmethod(lambda cls: (_ for _ in ()).throw(ConfigError("Broken config."))),
    )
    monkeypatch.setattr("stow.desktop._show_error", messages.append)
    assert main() == 2
    assert messages == ["Broken config."]


def test_main_opens_an_existing_instance(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    config = make_config(tmp_path)
    opened: list[str] = []
    monkeypatch.setattr("stow.desktop.Config.from_env", classmethod(lambda cls: config))
    monkeypatch.setattr("stow.desktop._install_file_logging", lambda cfg: None)
    monkeypatch.setattr(
        "stow.desktop.find_running_instance",
        lambda host, preferred: "http://127.0.0.1:8080",
    )
    monkeypatch.setattr("stow.desktop._open_browser", opened.append)
    assert main() == 0
    assert opened == ["http://127.0.0.1:8080"]


def test_main_reports_no_port(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    config = make_config(tmp_path)
    messages: list[str] = []
    monkeypatch.setattr("stow.desktop.Config.from_env", classmethod(lambda cls: config))
    monkeypatch.setattr("stow.desktop._install_file_logging", lambda cfg: None)
    monkeypatch.setattr("stow.desktop.find_running_instance", lambda host, preferred: None)
    monkeypatch.setattr(
        "stow.desktop.choose_port",
        lambda host, preferred: (_ for _ in ()).throw(PortUnavailable("No port.")),
    )
    monkeypatch.setattr("stow.desktop._show_error", messages.append)
    assert main() == 2
    assert messages == ["No port."]


def test_show_error_does_not_raise() -> None:
    _show_error("A problem.")
