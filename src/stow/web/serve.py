from __future__ import annotations

import logging

from stow.config import Config
from stow.web.app import create_app

log = logging.getLogger(__name__)


def serve(config: Config, *, threads: int = 4) -> None:
    """Run the app with Waitress, the production WSGI server."""
    from waitress import serve as waitress_serve

    app = create_app(config)
    log.info("Stow listening on %s", config.url_for_browser)
    waitress_serve(app, host=config.host, port=config.port, threads=threads)
