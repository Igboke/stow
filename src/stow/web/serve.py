from __future__ import annotations

import logging

from stow.config import Config
from stow.web.app import create_app

log = logging.getLogger(__name__)


def serve(config: Config, *, threads: int = 4) -> None:
    """Run the app with Waitress, the production WSGI server."""
    from waitress import serve as waitress_serve

    app = create_app(config)
    worker = app.extensions["stow_worker"]
    if config.worker_enabled:
        worker.start()
    log.info("Stow listening on %s", config.url_for_browser)
    try:
        waitress_serve(app, host=config.host, port=config.port, threads=threads)
    finally:
        if config.worker_enabled:
            worker.stop()
