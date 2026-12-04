from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import replace
from logging.handlers import RotatingFileHandler
from pathlib import Path

from stow.config import Config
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
        log.info("event=desktop.browser_suppressed url=%s", url)
        return
    try:
        webbrowser.open(url)
    except Exception:  # pragma: no cover - browser integration is best effort
        log.warning("Could not open the browser at %s", url)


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

    setup_logging(config.log_level)
    _install_file_logging(config)
    log.info("event=desktop.start version=%s", config.url_for_browser)

    explicit_port = os.environ.get("STOW_PORT")
    preferred = config.port if explicit_port else None
    running = find_running_instance(config.host, preferred)
    if running is not None:
        log.info("event=desktop.existing url=%s", running)
        _open_browser(running)
        return 0

    try:
        port = choose_port(config.host, preferred)
    except PortUnavailable as exc:
        _show_error(str(exc))
        return 2
    config = replace(config, port=port)

    from waitress import create_server

    from stow.web.app import create_app

    app = create_app(config)
    worker = app.extensions["stow_worker"]
    if config.worker_enabled:
        worker.start()

    server = create_server(app, host=config.host, port=config.port, threads=4)
    errors: list[BaseException] = []

    def run_server() -> None:
        try:
            server.run()
        except BaseException as exc:  # pragma: no cover - process boundary
            errors.append(exc)

    thread = threading.Thread(target=run_server, name="stow-server", daemon=True)
    thread.start()
    try:
        if not _wait_for_health(config.url_for_browser):
            detail = str(errors[0]) if errors else "The local server did not start."
            _show_error(detail)
            return 2
        log.info("event=desktop.ready url=%s", config.url_for_browser)
        _open_browser(config.url_for_browser)
        try:
            thread.join()
        except KeyboardInterrupt:
            log.info("event=desktop.stop")
        return 0
    finally:
        server.close()
        if config.worker_enabled:
            worker.stop()
        thread.join(timeout=5)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
