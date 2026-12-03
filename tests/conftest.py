from __future__ import annotations

from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from stow.config import Config
from stow.infra.fake_downloader import FakeDownloader
from stow.web.app import create_app


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(
        host="127.0.0.1",
        port=8080,
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        log_level="WARNING",
    )


@pytest.fixture
def fake_downloader() -> FakeDownloader:
    return FakeDownloader()


@pytest.fixture
def app(config: Config, fake_downloader: FakeDownloader) -> Flask:
    application = create_app(config=config, downloader=fake_downloader)
    application.config.update(TESTING=True)
    return application


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()
