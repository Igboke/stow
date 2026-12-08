from __future__ import annotations

import json
import logging
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable, Mapping
from dataclasses import replace
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
from urllib.parse import quote

from flask import Flask

from stow.config import Config, is_loopback
from stow.desktop_settings import STATE_FILE, DesktopSettings, DesktopSettingsStore
from stow.domain.errors import ConfigError
from stow.logging import setup_logging

log = logging.getLogger(__name__)

PORT_RANGE = range(8080, 8091)


class PortUnavailable(RuntimeError):
    """No usable loopback port was found."""


def _bundled_ffmpeg() -> str | None:
    """Return the ffmpeg shipped next to a frozen executable, if any."""
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        return None
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    path = Path(base) / name
    return str(path) if path.is_file() else None


def _port_is_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def choose_port(host: str, preferred: int | None) -> int:
    if preferred is not None:
        if _port_is_free(host, preferred):
            return preferred
        raise PortUnavailable(f"Port {preferred} is already in use.")
    for port in PORT_RANGE:
        if _port_is_free(host, port):
            return port
    raise PortUnavailable("No free port in the 8080-8090 range.")


def _stow_is_running(base_url: str) -> bool:
    try:
        with urllib.request.urlopen(  # noqa: S310 - URL is built from loopback config
            f"{base_url}/api/health", timeout=0.6
        ) as response:
            data = json.load(response)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return False
    return isinstance(data, dict) and data.get("app") == "stow"


def find_running_instance(host: str, preferred: int | None) -> str | None:
    ports = [preferred] if preferred is not None else list(PORT_RANGE)
    browser_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host  # noqa: S104
    for port in ports:
        base_url = f"http://{browser_host}:{port}"
        if _stow_is_running(base_url):
            return base_url
    return None


def _open_browser(url: str) -> None:
    if os.environ.get("STOW_NO_BROWSER") == "1":
        log.info("event=desktop.browser_suppressed url=%s", url.split("?", 1)[0])
        return
    try:
        webbrowser.open(url)
    except Exception:  # pragma: no cover - browser integration is best effort
        log.warning("Could not open the browser at %s", url)


def browser_url(base_url: str, token: str | None) -> str:
    """Open the local UI already authenticated, without logging the token."""
    if not token:
        return base_url
    return f"{base_url}/?token={quote(token, safe='')}"


def load_desktop_config(
    base: Config,
    store: DesktopSettingsStore,
    env: Mapping[str, str] | None = None,
) -> tuple[Config, bool]:
    """Merge the saved phone-access choice into the environment config.

    Returns the effective config and whether this process may manage phone
    access. Explicit ``STOW_HOST``/``STOW_TOKEN`` values always win and leave
    management to the person who started Stow.
    """
    source = os.environ if env is None else env
    settings = store.load()
    if settings.allow_any_url is not None:
        base = replace(base, allow_any_url=settings.allow_any_url)
    if source.get("STOW_HOST") or source.get("STOW_TOKEN"):
        return base, False

    if not settings.phone_access:
        return replace(base, host="127.0.0.1", token=None), True

    token = settings.token
    if token is None or len(token) < 24:
        token = secrets.token_urlsafe(32)
        store.save(
            DesktopSettings(
                phone_access=True,
                token=token,
                allow_any_url=settings.allow_any_url,
            )
        )
    return (
        replace(
            base,
            host="0.0.0.0",  # noqa: S104 - phone access is an explicit opt-in
            token=token,
            allow_unauthenticated_bind=False,
        ),
        True,
    )


def _waitress_server(app: Flask, *, host: str, port: int, threads: int) -> Any:
    from waitress import create_server

    return create_server(app, host=host, port=port, threads=threads)


class DesktopRuntime:
    """Owns the Waitress server so phone access can be toggled live."""

    def __init__(
        self,
        app: Flask,
        config: Config,
        store: DesktopSettingsStore,
        *,
        server_factory: Callable[..., Any] = _waitress_server,
    ) -> None:
        self.app = app
        self.config = config
        self.store = store
        self._server_factory = server_factory
        self._lock = threading.RLock()
        self._server: Any = None
        self._thread: threading.Thread | None = None
        self._generation = 0
        self._stop_event = threading.Event()
        self._stopping_servers: set[int] = set()
        self._last_error: str | None = None

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def start(self) -> None:
        with self._lock:
            self._start_server(self.config)

    def wait(self) -> None:
        self._stop_event.wait()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            self._stop_server()

    def enable(self) -> Config:
        with self._lock:
            token = self.config.token or secrets.token_urlsafe(32)
            new_config = replace(
                self.config,
                host="0.0.0.0",  # noqa: S104 - explicit user action
                token=token,
                allow_unauthenticated_bind=False,
            )
            self.store.save(self._settings_for(new_config, current=self.store.load()))
            self._schedule_locked(new_config)
            return new_config

    def disable(self) -> Config:
        with self._lock:
            new_config = replace(
                self.config,
                host="127.0.0.1",
                token=None,
                allow_unauthenticated_bind=False,
            )
            self.store.save(self._settings_for(new_config, current=self.store.load()))
            self._schedule_locked(new_config)
            return new_config

    def _schedule_locked(self, new_config: Config) -> None:
        old_config = self.config
        self.app.extensions["stow_config"] = new_config
        self.config = new_config
        self._last_error = None
        self._generation += 1
        generation = self._generation
        timer = threading.Timer(0.35, self._rebind, args=(old_config, new_config, generation))
        timer.daemon = True
        timer.start()

    def _rebind(self, old_config: Config, new_config: Config, generation: int) -> None:
        with self._lock:
            if generation != self._generation:
                return
            self._stop_server()
            try:
                self._start_server_with_retry(new_config)
            except OSError:
                log.exception("event=desktop.rebind_failed host=%s", new_config.host)
                self._last_error = (
                    "Couldn't switch network mode. Check the port and firewall, then try again."
                )
                self.app.extensions["stow_config"] = old_config
                self.config = old_config
                self.store.save(self._settings_for(old_config, current=self.store.load()))
                try:
                    self._start_server_with_retry(old_config)
                except OSError:
                    log.exception("event=desktop.rebind_rollback_failed")
                    self._last_error = "The local server stopped. Restart Stow."
                    self._stop_event.set()

    def _start_server_with_retry(self, config: Config) -> None:
        last_error: OSError | None = None
        for attempt in range(5):
            try:
                self._start_server(config)
                return
            except OSError as exc:
                last_error = exc
                if attempt < 4:
                    time.sleep(0.1)
        if last_error is not None:
            raise last_error

    def _start_server(self, config: Config) -> None:
        server = self._server_factory(
            self.app,
            host=config.host,
            port=config.port,
            threads=4,
        )
        thread = threading.Thread(
            target=self._run_server,
            args=(server,),
            name="stow-server",
            daemon=True,
        )
        thread.start()
        self._server = server
        self._thread = thread

    def _run_server(self, server: Any) -> None:
        try:
            server.run()
        except BaseException:
            if id(server) in self._stopping_servers or self._stop_event.is_set():
                return
            log.exception("event=desktop.server_stopped")
            self._last_error = "The local server stopped. Restart Stow."
            self._stop_event.set()

    def _stop_server(self) -> None:
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        if server is not None:
            self._stopping_servers.add(id(server))
            server.close()
        if thread is not None:
            thread.join(timeout=5)

    @staticmethod
    def _settings_for(config: Config, *, current: DesktopSettings | None = None) -> DesktopSettings:
        existing = current or DesktopSettings()
        if is_loopback(config.host) or not config.token:
            return replace(existing, phone_access=False, token=None)
        return replace(existing, phone_access=True, token=config.token)


def _log_path(config: Config) -> Path:
    return config.log_path


def _install_file_logging(config: Config) -> None:
    handler = RotatingFileHandler(
        _log_path(config),
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.getLogger().addHandler(handler)


def _show_error(message: str) -> None:
    log.error("%s", message)
    if os.name == "nt":  # pragma: no cover - Windows-only dialog
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, message, "Stow", 0x10)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":  # pragma: no cover - macOS-only dialog
        script = 'display alert "Stow" message "Stow hit an error. See the log for details."'
        subprocess.run(  # noqa: S603 - fixed macOS dialog command
            ["osascript", "-e", script],  # noqa: S607
            check=False,
        )
    else:  # pragma: no cover - terminal fallback
        print(f"stow: {message}", file=sys.stderr)


def _wait_for_health(base_url: str, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _stow_is_running(base_url):
            return True
        time.sleep(0.2)
    return False


def main() -> int:
    bundled = _bundled_ffmpeg()
    if bundled:
        os.environ.setdefault("STOW_FFMPEG", bundled)

    try:
        config = Config.from_env()
        config.ensure_dirs()
    except ConfigError as exc:
        _show_error(exc.message)
        return 2

    store = DesktopSettingsStore(config.data_dir / STATE_FILE)
    config, manageable = load_desktop_config(config, store)

    setup_logging(config.log_level)
    _install_file_logging(config)
    log.info("event=desktop.start url=%s", config.url_for_browser)

    explicit_port = os.environ.get("STOW_PORT")
    preferred = config.port if explicit_port else None
    running = find_running_instance(config.host, preferred)
    if running is not None:
        log.info("event=desktop.existing url=%s", running)
        _open_browser(browser_url(running, config.token))
        return 0

    try:
        port = choose_port(config.host, preferred)
    except PortUnavailable as exc:
        _show_error(str(exc))
        return 2
    config = replace(config, port=port)

    from stow.web.app import create_app

    app = create_app(config)
    worker = app.extensions["stow_worker"]
    runtime = DesktopRuntime(app, config, store)
    if manageable:
        app.extensions["stow_phone_access"] = runtime
    if config.worker_enabled:
        worker.start()

    try:
        try:
            runtime.start()
        except OSError as exc:
            _show_error(f"Couldn't start the local server: {exc}")
            return 2
        if not _wait_for_health(config.url_for_browser):
            _show_error(runtime.last_error or "The local server did not start.")
            return 2
        log.info("event=desktop.ready url=%s", config.url_for_browser)
        _open_browser(browser_url(config.url_for_browser, config.token))
        try:
            runtime.wait()
        except KeyboardInterrupt:
            log.info("event=desktop.stop")
        return 0
    finally:
        runtime.stop()
        if config.worker_enabled:
            worker.stop()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
