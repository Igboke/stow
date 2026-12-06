from __future__ import annotations

import pytest

from stow.domain.enums import JobKind, ResolveMode
from stow.domain.errors import BotCheck, InvalidUrl, ResolveFailed
from stow.domain.models import PlaylistInfo, VideoInfo
from stow.infra.fake_downloader import FakeDownloader
from stow.services.resolve import ResolveService

VIDEO_URL = "https://youtu.be/dQw4w9WgXcQ"
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLabcdefghijklmnopqrstuvwxyz012345"
AMBIGUOUS_URL = (
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabcdefghijklmnopqrstuvwxyz012345"
)


def test_resolve_video_canonicalizes_before_calling_engine() -> None:
    downloader = FakeDownloader()
    media = ResolveService(downloader).resolve(VIDEO_URL)
    assert isinstance(media, VideoInfo)
    assert media.available_modes == (JobKind.VIDEO,)
    assert downloader.calls == [("https://www.youtube.com/watch?v=dQw4w9WgXcQ", JobKind.VIDEO)]


def test_ambiguous_auto_returns_video_with_both_modes() -> None:
    downloader = FakeDownloader()
    media = ResolveService(downloader).resolve(AMBIGUOUS_URL, ResolveMode.AUTO)
    assert isinstance(media, VideoInfo)
    assert media.available_modes == (JobKind.VIDEO, JobKind.PLAYLIST)
    assert downloader.calls[0][1] is JobKind.VIDEO


def test_ambiguous_playlist_mode_calls_playlist() -> None:
    downloader = FakeDownloader()
    media = ResolveService(downloader).resolve(AMBIGUOUS_URL, ResolveMode.PLAYLIST)
    assert isinstance(media, PlaylistInfo)
    assert media.available_modes == (JobKind.VIDEO, JobKind.PLAYLIST)
    assert downloader.calls == [
        (
            "https://www.youtube.com/playlist?list=PLabcdefghijklmnopqrstuvwxyz012345",
            JobKind.PLAYLIST,
        )
    ]


def test_pure_playlist_has_only_playlist_mode() -> None:
    media = ResolveService(FakeDownloader()).resolve(PLAYLIST_URL)
    assert isinstance(media, PlaylistInfo)
    assert media.available_modes == (JobKind.PLAYLIST,)


def test_invalid_mode_is_rejected_before_calling_engine() -> None:
    downloader = FakeDownloader()
    with pytest.raises(InvalidUrl):
        ResolveService(downloader).resolve(PLAYLIST_URL, ResolveMode.VIDEO)
    assert downloader.calls == []


def test_engine_errors_propagate() -> None:
    with pytest.raises(BotCheck):
        ResolveService(FakeDownloader()).resolve("https://youtu.be/bot")


def test_engine_failure_is_not_swallowed() -> None:
    with pytest.raises(BotCheck):
        ResolveService(FakeDownloader(fail_with=BotCheck())).resolve(VIDEO_URL)


def test_resolve_keeps_engine_metadata() -> None:
    media = ResolveService(FakeDownloader()).resolve(VIDEO_URL)
    assert isinstance(media, VideoInfo)
    assert media.title == "A sample video"
    assert media.duration == 724
    assert len(media.formats) == 4


class _WrongKindDownloader:
    def __init__(self, media: VideoInfo | PlaylistInfo) -> None:
        self.media = media

    def resolve(self, url: str, kind: JobKind) -> VideoInfo | PlaylistInfo:
        return self.media


def test_video_request_rejects_playlist_result() -> None:
    playlist = FakeDownloader().resolve(PLAYLIST_URL, JobKind.PLAYLIST)
    service = ResolveService(_WrongKindDownloader(playlist))  # type: ignore[arg-type]
    with pytest.raises(ResolveFailed):
        service.resolve(VIDEO_URL)


def test_playlist_request_rejects_video_result() -> None:
    video = FakeDownloader().resolve(VIDEO_URL, JobKind.VIDEO)
    service = ResolveService(_WrongKindDownloader(video))  # type: ignore[arg-type]
    with pytest.raises(ResolveFailed):
        service.resolve(PLAYLIST_URL)


def allow_public_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("stow.domain.urls._resolve_host", lambda _host: ("93.184.216.34",))


def test_generic_video_uses_engine_kind_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    allow_public_hosts(monkeypatch)
    downloader = FakeDownloader()
    media = ResolveService(downloader, allow_any_url=True).resolve("https://vimeo.com/12345")
    assert isinstance(media, VideoInfo)
    assert media.webpage_url == "https://vimeo.com/12345"
    assert media.available_modes == (JobKind.VIDEO,)
    assert downloader.any_calls == ["https://vimeo.com/12345"]


def test_generic_playlist_uses_engine_kind_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    allow_public_hosts(monkeypatch)
    media = ResolveService(FakeDownloader(), allow_any_url=True).resolve(
        "https://vimeo.com/playlist/12345"
    )
    assert isinstance(media, PlaylistInfo)
    assert media.available_modes == (JobKind.PLAYLIST,)


def test_generic_video_mode_skips_kind_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    allow_public_hosts(monkeypatch)
    downloader = FakeDownloader()
    media = ResolveService(downloader, allow_any_url=True).resolve(
        "https://vimeo.com/12345",
        ResolveMode.VIDEO,
    )
    assert isinstance(media, VideoInfo)
    assert downloader.calls == [("https://vimeo.com/12345", JobKind.VIDEO)]
    assert downloader.any_calls == []


def test_generic_urls_stay_disabled_by_default() -> None:
    with pytest.raises(InvalidUrl):
        ResolveService(FakeDownloader()).resolve("https://vimeo.com/12345")
