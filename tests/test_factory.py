from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from stow.config import Config
from stow.infra.factory import build_downloader
from stow.infra.fake_downloader import FakeDownloader
from stow.infra.ytdlp_downloader import YtDlpDownloader


def test_build_downloader_uses_fake_when_configured(config: Config) -> None:
    downloader = build_downloader(replace(config, fake_downloader=True))
    assert isinstance(downloader, FakeDownloader)
    assert downloader._tick_delay == 0.0

    delayed = build_downloader(replace(config, fake_downloader=True, fake_delay=0.5))
    assert isinstance(delayed, FakeDownloader)
    assert delayed._tick_delay == 0.5


def test_build_downloader_uses_ytdlp_by_default(config: Config) -> None:
    downloader = build_downloader(config)
    assert isinstance(downloader, YtDlpDownloader)


def test_build_downloader_passes_cookies_file(config: Config, tmp_path: Path) -> None:
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    downloader = build_downloader(replace(config, cookies_file=cookies))
    assert isinstance(downloader, YtDlpDownloader)
    assert downloader._cookies_file == cookies


def test_build_downloader_can_pick_up_a_later_import(config: Config) -> None:
    downloader = build_downloader(config)
    assert isinstance(downloader, YtDlpDownloader)
    assert downloader._default_cookies_file == config.default_cookies_file
