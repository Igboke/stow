from __future__ import annotations

from stow.config import Config
from stow.infra.fake_downloader import FakeDownloader
from stow.infra.ytdlp_downloader import YtDlpDownloader
from stow.ports.downloader import Downloader


def build_downloader(config: Config) -> Downloader:
    if config.fake_downloader:
        return FakeDownloader(tick_delay=config.fake_delay)
    return YtDlpDownloader(
        ffmpeg_path=config.ffmpeg_path,
        resolve_timeout=config.resolve_timeout,
        cache_dir=config.data_dir / "yt-dlp-cache",
        cookies_file=config.cookies_file,
        default_cookies_file=config.default_cookies_file,
    )
