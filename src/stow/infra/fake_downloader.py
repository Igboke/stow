from __future__ import annotations

from stow.domain.enums import JobKind
from stow.domain.errors import (
    AgeRestricted,
    BotCheck,
    DownloadFailed,
    Forbidden,
    PrivateVideo,
    Unavailable,
    UnsupportedUrl,
)
from stow.domain.formats import build_presets
from stow.domain.models import (
    DownloadRequest,
    DownloadResult,
    FormatInfo,
    PlaylistEntry,
    PlaylistInfo,
    VideoInfo,
)
from stow.ports.downloader import CancelCheck, ProgressCallback

DEFAULT_VIDEO_ID = "dQw4w9WgXcQ"


def _fake_formats() -> tuple[FormatInfo, ...]:
    return (
        FormatInfo(
            id="137",
            ext="mp4",
            resolution="1920x1080",
            height=1080,
            fps=30.0,
            vcodec="avc1.640028",
            acodec="none",
            filesize=150_000_000,
            note="1080p video only",
        ),
        FormatInfo(
            id="136",
            ext="mp4",
            resolution="1280x720",
            height=720,
            fps=30.0,
            vcodec="avc1.4d401f",
            acodec="none",
            filesize=75_000_000,
            note="720p video only",
        ),
        FormatInfo(
            id="18",
            ext="mp4",
            resolution="640x360",
            height=360,
            fps=30.0,
            vcodec="avc1.42001e",
            acodec="mp4a.40.2",
            filesize=20_000_000,
            note="360p",
        ),
        FormatInfo(
            id="140",
            ext="m4a",
            resolution="audio only",
            vcodec="none",
            acodec="mp4a.40.2",
            filesize=12_000_000,
            note="medium audio",
        ),
    )


def _fake_video(url: str) -> VideoInfo:
    video_id = DEFAULT_VIDEO_ID
    marker = "?v="
    if marker in url:
        video_id = url.split(marker, 1)[1].split("&", 1)[0] or DEFAULT_VIDEO_ID
    formats = _fake_formats()
    return VideoInfo(
        id=video_id,
        title="A sample video",
        channel="Sample channel",
        duration=724,
        thumbnail=None,
        webpage_url=f"https://www.youtube.com/watch?v={video_id}",
        formats=formats,
        presets=build_presets(formats),
    )


def _fake_playlist(url: str) -> PlaylistInfo:
    durations = (724, 90, 120, 75, 45)
    entries = tuple(
        PlaylistEntry(
            index=index,
            id=f"sample{index:05d}",
            title=f"Sample video {index}",
            duration=duration,
            thumbnail=None,
            url=f"https://www.youtube.com/watch?v=sample{index:05d}",
        )
        for index, duration in enumerate(durations, start=1)
    )
    return PlaylistInfo(
        id="PLfake0000000000000000000000000001",
        title="A sample playlist",
        channel="Sample channel",
        count=len(entries),
        duration=sum(durations),
        thumbnail=None,
        webpage_url=url,
        entries=entries,
    )


_MARKERS = (
    ("v=bot", BotCheck),
    ("v=private", PrivateVideo),
    ("v=missing", Unavailable),
    ("v=unsupported", UnsupportedUrl),
    ("v=age", AgeRestricted),
    ("v=forbidden", Forbidden),
    ("v=fail", DownloadFailed),
)


class FakeDownloader:
    """A deterministic engine for tests and ``STOW_FAKE=1`` UI runs.

    It never touches the network. Special video IDs trigger specific errors so
    the API and UI error states are easy to exercise.
    """

    def __init__(self, *, fail_with: Exception | None = None) -> None:
        self._fail_with = fail_with
        self.calls: list[tuple[str, JobKind]] = []

    def resolve(self, url: str, kind: JobKind) -> VideoInfo | PlaylistInfo:
        self.calls.append((url, kind))
        if self._fail_with is not None:
            raise self._fail_with
        for marker, error_type in _MARKERS:
            if marker in url:
                raise error_type()
        if kind is JobKind.PLAYLIST:
            return _fake_playlist(url)
        return _fake_video(url)

    def download(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback,
        is_cancelled: CancelCheck,
    ) -> DownloadResult:  # pragma: no cover - implemented in Milestone 3
        raise NotImplementedError("Downloading is implemented in Milestone 3.")

    def version(self) -> str:
        return "fake-2026.01.01"

    def ffmpeg_available(self) -> bool:
        return True


__all__ = ["DEFAULT_VIDEO_ID", "FakeDownloader"]
