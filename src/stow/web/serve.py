from __future__ import annotations

import logging

from stow.config import Config, is_loopback
from stow.web.app import create_app
from stow.web.pairing import detect_lan_addresses, is_wsl

log = logging.getLogger(__name__)


def serve(config: Config, *, threads: int = 4) -> None:
    """Run the app with Waitress, the production WSGI server."""
    from waitress import serve as waitress_serve

    app = create_app(config)
    worker = app.extensions["stow_worker"]
    if config.worker_enabled:
        worker.start()
    log.info("event=server.listening host=%s port=%s", config.host, config.port)
    log.info("event=server.browser_url url=%s", config.url_for_browser)
    if not is_loopback(config.host):
        addresses = detect_lan_addresses()
        log.info("event=server.lan_addresses addresses=%s", ",".join(addresses) or "none")
    if is_wsl():
        log.warning(
            "event=server.wsl The WSL address is not reachable from a phone. "
            "Run Stow on Windows, use WSL mirrored networking, or forward the port "
            "and set STOW_PUBLIC_HOST to the Windows Wi-Fi address."
        )
    try:
        waitress_serve(app, host=config.host, port=config.port, threads=threads)
    finally:
        if config.worker_enabled:
            worker.stop()
