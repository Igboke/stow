from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from flask import Flask

from stow.config import Config
from stow.desktop import DesktopRuntime, browser_url, load_desktop_config
from stow.desktop_settings import DesktopSettings, DesktopSettingsStore


def make_config(tmp_path: Path, **overrides: object) -> Config:
    values: dict[str, object] = {
        "data_dir": tmp_path / "data",
        "download_dir": tmp_path / "downloads",
        "log_level": "WARNING",
    }
    values.update(overrides)
    return Config(**values)  # type: ignore[arg-type]


def make_app(config: Config) -> Flask:
    app = Flask(__name__)
    app.extensions["stow_config"] = config
    return app


def test_browser_url_only_adds_a_token_when_present() -> None:
    assert browser_url("http://127.0.0.1:8080", None) == "http://127.0.0.1:8080"
    assert browser_url("http://127.0.0.1:8080", "a b/c") == "http://127.0.0.1:8080/?token=a%20b%2Fc"


def test_load_desktop_config_defaults_to_local(tmp_path: Path) -> None:
    store = DesktopSettingsStore(tmp_path / "desktop.json")
    config, manageable = load_desktop_config(make_config(tmp_path), store, env={})
    assert manageable is True
    assert config.host == "127.0.0.1"
    assert config.token is None


def test_load_desktop_config_restores_phone_access(tmp_path: Path) -> None:
    store = DesktopSettingsStore(tmp_path / "desktop.json")
    store.save(DesktopSettings(phone_access=True, token="saved-token-value-1234567890"))

    config, manageable = load_desktop_config(make_config(tmp_path), store, env={})
    assert manageable is True
    assert config.host == "0.0.0.0"
    assert config.token == "saved-token-value-1234567890"


def test_load_desktop_config_repairs_a_weak_token(tmp_path: Path) -> None:
    store = DesktopSettingsStore(tmp_path / "desktop.json")
    store.save(DesktopSettings(phone_access=True, token="short"))

    config, manageable = load_desktop_config(make_config(tmp_path), store, env={})
    assert manageable is True
    assert config.host == "0.0.0.0"
    assert config.token is not None
    assert len(config.token) >= 32
    assert store.load() == DesktopSettings(phone_access=True, token=config.token)


def test_explicit_environment_disables_management(tmp_path: Path) -> None:
    store = DesktopSettingsStore(tmp_path / "desktop.json")
    base = make_config(tmp_path, token="explicit-token")
    config, manageable = load_desktop_config(
        base,
        store,
        env={"STOW_HOST": "0.0.0.0", "STOW_TOKEN": "explicit-token"},
    )
    assert manageable is False
    assert config == base


def test_load_desktop_config_applies_saved_any_url_choice(tmp_path: Path) -> None:
    store = DesktopSettingsStore(tmp_path / "desktop.json")
    store.save(DesktopSettings(allow_any_url=True))

    config, _ = load_desktop_config(make_config(tmp_path), store, env={})
    assert config.allow_any_url is True


def test_phone_changes_preserve_the_saved_any_url_choice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_immediate_timers(monkeypatch)
    config = make_config(tmp_path)
    harness = RuntimeHarness(tmp_path, config)
    harness.store.save(DesktopSettings(allow_any_url=True))
    harness.runtime.start()

    harness.runtime.enable()
    assert harness.store.load() == DesktopSettings(
        phone_access=True,
        token=harness.runtime.config.token,
        allow_any_url=True,
    )

    harness.runtime.disable()
    assert harness.store.load() == DesktopSettings(allow_any_url=True)
    harness.runtime.stop()


class FakeServer:
    def __init__(self, host: str, port: int, threads: int) -> None:
        self.host = host
        self.port = port
        self.threads = threads
        self.done = threading.Event()
        self.closed = threading.Event()

    def run(self) -> None:
        self.done.wait(10)

    def close(self) -> None:
        self.closed.set()
        self.done.set()


class FakeTimers:
    def __init__(self) -> None:
        self.timers: list[FakeTimer] = []

    def __call__(self, interval: float, function: Any, args: tuple[Any, ...] = ()) -> FakeTimer:
        timer = FakeTimer(interval, function, args)
        self.timers.append(timer)
        return timer


class FakeTimer:
    def __init__(self, interval: float, function: Any, args: tuple[Any, ...]) -> None:
        self.interval = interval
        self.function = function
        self.args = args
        self.daemon = False
        self.started = False

    def start(self) -> None:
        self.started = True
        self.function(*self.args)


def install_immediate_timers(monkeypatch: pytest.MonkeyPatch) -> FakeTimers:
    timers = FakeTimers()
    monkeypatch.setattr("stow.desktop.threading.Timer", timers)
    return timers


class RuntimeHarness:
    def __init__(
        self, tmp_path: Path, config: Config, *, fail_hosts: set[str] | None = None
    ) -> None:
        self.store = DesktopSettingsStore(tmp_path / "desktop.json")
        self.app = make_app(config)
        self.servers: list[FakeServer] = []
        self.calls: list[tuple[str, int]] = []
        self.fail_hosts = fail_hosts or set()
        self.runtime = DesktopRuntime(
            self.app,
            config,
            self.store,
            server_factory=self.factory,
        )

    def factory(self, app: Flask, *, host: str, port: int, threads: int) -> FakeServer:
        assert app is self.app
        self.calls.append((host, port))
        if host in self.fail_hosts:
            raise OSError(f"cannot bind {host}")
        server = FakeServer(host, port, threads)
        self.servers.append(server)
        return server


def test_runtime_starts_and_stops(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    harness = RuntimeHarness(tmp_path, config)
    harness.runtime.start()
    assert harness.runtime.config.host == "127.0.0.1"
    assert harness.servers[0].host == "127.0.0.1"
    harness.runtime.stop()
    assert harness.servers[0].closed.is_set()


def test_runtime_enables_phone_access(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_immediate_timers(monkeypatch)
    config = make_config(tmp_path)
    harness = RuntimeHarness(tmp_path, config)
    harness.runtime.start()

    enabled = harness.runtime.enable()
    assert enabled.host == "0.0.0.0"
    assert enabled.token is not None
    assert harness.runtime.config == enabled
    assert harness.app.extensions["stow_config"] == enabled
    assert harness.calls[-1] == ("0.0.0.0", 8080)
    assert harness.servers[0].closed.is_set()
    assert harness.store.load() == DesktopSettings(phone_access=True, token=enabled.token)
    assert harness.runtime.last_error is None
    harness.runtime.stop()


def test_runtime_disables_phone_access(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_immediate_timers(monkeypatch)
    config = make_config(tmp_path, host="0.0.0.0", token="token-value")
    harness = RuntimeHarness(tmp_path, config)
    harness.runtime.start()

    disabled = harness.runtime.disable()
    assert disabled.host == "127.0.0.1"
    assert disabled.token is None
    assert harness.runtime.config == disabled
    assert harness.store.load() == DesktopSettings()
    assert harness.calls[-1] == ("127.0.0.1", 8080)
    assert harness.servers[0].closed.is_set()
    harness.runtime.stop()


def test_runtime_rolls_back_a_failed_rebind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_immediate_timers(monkeypatch)
    monkeypatch.setattr("stow.desktop.time.sleep", lambda _seconds: None)
    config = make_config(tmp_path)
    harness = RuntimeHarness(tmp_path, config, fail_hosts={"0.0.0.0"})
    harness.runtime.start()

    harness.runtime.enable()

    assert harness.runtime.config.host == "127.0.0.1"
    assert harness.app.extensions["stow_config"].host == "127.0.0.1"
    assert harness.store.load() == DesktopSettings()
    assert harness.runtime.last_error is not None
    assert "switch network mode" in harness.runtime.last_error
    assert harness.servers[-1].host == "127.0.0.1"
    assert harness.servers[-1].closed.is_set() is False
    harness.runtime.stop()


def test_runtime_stops_when_rollback_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_immediate_timers(monkeypatch)
    monkeypatch.setattr("stow.desktop.time.sleep", lambda _seconds: None)
    config = make_config(tmp_path, host="0.0.0.0", token="token-value")
    harness = RuntimeHarness(tmp_path, config)
    harness.runtime.start()

    harness.fail_hosts = {"0.0.0.0", "127.0.0.1"}
    harness.runtime.disable()

    assert harness.runtime.last_error == "The local server stopped. Restart Stow."
    assert harness.runtime._stop_event.is_set()
