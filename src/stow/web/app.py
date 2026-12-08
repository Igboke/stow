from __future__ import annotations

from dataclasses import replace

from flask import Flask, request

from stow.config import Config
from stow.desktop_settings import STATE_FILE, DesktopSettingsStore
from stow.domain.errors import PayloadTooLarge
from stow.infra.db import Database
from stow.infra.factory import build_downloader
from stow.infra.file_store import LocalFileStore
from stow.infra.repositories import SqliteFileRepository, SqliteJobRepository
from stow.logging import setup_logging
from stow.ports.downloader import Downloader
from stow.services.control import JobControl
from stow.services.jobs import JobService
from stow.services.settings import MAX_COOKIE_BYTES, SettingsService
from stow.services.worker import Worker
from stow.web.api import bp as api_bp
from stow.web.errors import install_error_handlers
from stow.web.headers import install_security_headers
from stow.web.pages import bp as pages_bp
from stow.web.pairing import PairingManager
from stow.web.pairing import api_bp as pairing_api_bp
from stow.web.pairing import page_bp as pairing_page_bp
from stow.web.security import install_token_guard

MAX_BODY_BYTES = 64 * 1024
MAX_UPLOAD_BYTES = MAX_COOKIE_BYTES + 64 * 1024
COOKIE_UPLOAD_PATH = "/api/settings/cookies"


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

    settings_store = DesktopSettingsStore(resolved.data_dir / STATE_FILE)
    stored = settings_store.load()
    if stored.allow_any_url is not None:
        resolved = replace(resolved, allow_any_url=stored.allow_any_url)

    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
        static_url_path="/static",
    )
    app.json.ensure_ascii = False  # type: ignore[attr-defined]
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
    app.config["MAX_FORM_MEMORY_SIZE"] = MAX_UPLOAD_BYTES

    @app.before_request
    def _limit_request_body() -> None:
        if request.path == COOKIE_UPLOAD_PATH and request.method == "POST":
            return
        length = request.content_length
        if length is not None and length > MAX_BODY_BYTES:
            raise PayloadTooLarge()

    database = Database(resolved.db_path)
    database.initialize()
    job_repository = SqliteJobRepository(database)
    file_repository = SqliteFileRepository(database)
    file_store = LocalFileStore(resolved.download_dir)
    control = JobControl()
    engine = downloader or build_downloader(resolved)
    worker = Worker(
        repository=job_repository,
        file_repository=file_repository,
        file_store=file_store,
        downloader=engine,
        control=control,
        archive_dir=resolved.archive_dir,
        max_jobs=resolved.max_jobs,
    )
    default_cookies = resolved.default_cookies_file
    cookies_managed = resolved.cookies_file is None or resolved.cookies_file == default_cookies
    settings_service = SettingsService(
        data_dir=resolved.data_dir,
        store=settings_store,
        allow_any_url=resolved.allow_any_url,
        explicit_cookies_file=None if cookies_managed else resolved.cookies_file,
        cookies_managed=cookies_managed,
    )
    jobs = JobService(
        job_repository,
        control=control,
        wake=worker.wake,
        archive_dir=resolved.archive_dir,
        allow_any_url=lambda: settings_service.allow_any_url,
    )

    app.extensions["stow_config"] = resolved
    app.extensions["stow_settings"] = settings_service
    app.extensions["stow_downloader"] = engine
    app.extensions["stow_database"] = database
    app.extensions["stow_job_repository"] = job_repository
    app.extensions["stow_file_repository"] = file_repository
    app.extensions["stow_file_store"] = file_store
    app.extensions["stow_jobs"] = jobs
    app.extensions["stow_worker"] = worker
    app.extensions["stow_pairing"] = PairingManager()

    app.register_blueprint(pages_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(pairing_page_bp)
    app.register_blueprint(pairing_api_bp)
    install_security_headers(app)
    install_error_handlers(app)
    install_token_guard(app)
    return app
