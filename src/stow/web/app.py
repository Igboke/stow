from __future__ import annotations

from flask import Flask

from stow.config import Config
from stow.infra.factory import build_downloader
from stow.logging import setup_logging
from stow.ports.downloader import Downloader
from stow.web.api import bp as api_bp
from stow.web.errors import install_error_handlers
from stow.web.security import install_token_guard

MAX_BODY_BYTES = 64 * 1024


def create_app(
    config: Config | None = None,
    downloader: Downloader | None = None,
) -> Flask:
    """Build the Flask app.

    Both dependencies are injectable so tests can use a fake engine and a
    temporary data directory without touching the network or the real home
    directory.
    """
    resolved = config or Config.from_env()
    resolved.ensure_dirs()
    setup_logging(resolved.log_level)

    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
        static_url_path="/static",
    )
    app.json.ensure_ascii = False  # type: ignore[attr-defined]
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY_BYTES

    app.extensions["stow_config"] = resolved
    app.extensions["stow_downloader"] = downloader or build_downloader(resolved)
    app.extensions["stow_worker_running"] = False

    app.register_blueprint(api_bp)
    install_error_handlers(app)
    install_token_guard(app)
    return app
