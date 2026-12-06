from __future__ import annotations

import time
from pathlib import Path

from stow.domain.enums import JobKind, QualityPreset
from stow.domain.errors import (
    AgeRestricted,
    BotCheck,
    DownloadCancelled,
    DownloadFailed,
    Forbidden,
    PrivateVideo,
    Unavailable,
    UnsupportedUrl,
)
from stow.domain.formats import build_presets, parse_playlist_items
from stow.domain.models import (
    DownloadRequest,
    DownloadResult,
    FormatInfo,
    PlaylistEntry,
    PlaylistInfo,
    ProgressUpdate,
    VideoInfo,
)
from stow.ports.downloader import CancelCheck, ProgressCallback

DEFAULT_VIDEO_ID = "dQw4w9WgXcQ"
LARGE_PLAYLIST_MARKER = "list=PLlarge"
LARGE_PLAYLIST_SIZE = 75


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
    webpage_url = f"https://www.youtube.com/watch?v={video_id}"
    if "youtube.com" not in url and "youtu.be" not in url:
        webpage_url = url
    return VideoInfo(
        id=video_id,
        title="A sample video",
        channel="Sample channel",
        duration=724,
        thumbnail=None,
        webpage_url=webpage_url,
        formats=formats,
        presets=build_presets(formats),
    )


def _fake_playlist(url: str) -> PlaylistInfo:
    large = LARGE_PLAYLIST_MARKER in url
    count = LARGE_PLAYLIST_SIZE if large else 5
    if large:
        durations = tuple(60 + (index * 17) % 240 for index in range(1, count + 1))
    else:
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
        id="PLlarge000000000000000000000000001" if large else "PLfake0000000000000000000000000001",
        title="A large playlist" if large else "A sample playlist",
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


def _selected_indices(spec: str | None, count: int) -> list[int]:
    """Expand a validated ``playlist_items`` value for the fake engine."""
    canonical = parse_playlist_items(spec)
    if canonical is None:
        return list(range(1, count + 1))
    selected: list[int] = []
    for token in canonical.split(","):
        start_text, _, end_text = token.partition("-")
        start = int(start_text)
        end = int(end_text) if end_text else start
        selected.extend(index for index in range(start, end + 1) if 1 <= index <= count)
    return sorted(dict.fromkeys(selected))


def _safe_name(value: str) -> str:
    cleaned = "".join(char if char not in '\\/:*?"<>|' else "_" for char in value).strip()
    return cleaned or "Untitled"


class FakeDownloader:
    """A deterministic engine for tests and ``STOW_FAKE=1`` UI runs.

    It never touches the network. Special video IDs trigger specific errors so
    the API and UI error states are easy to exercise.
    """

    def __init__(self, *, fail_with: Exception | None = None, tick_delay: float = 0.0) -> None:
        self._fail_with = fail_with
        self._tick_delay = tick_delay
        self.calls: list[tuple[str, JobKind]] = []
        self.any_calls: list[str] = []

    def resolve_any(self, url: str) -> VideoInfo | PlaylistInfo:
        self.any_calls.append(url)
        if self._fail_with is not None:
            raise self._fail_with
        for marker, error_type in _MARKERS:
            if marker in url:
                raise error_type()
        if "playlist" in url or "list=" in url:
            return _fake_playlist(url)
        return _fake_video(url)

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

    def _check(self, is_cancelled: CancelCheck) -> None:
        if is_cancelled():
            raise DownloadCancelled()
        if self._tick_delay:
            time.sleep(self._tick_delay)

    def download(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback,
        is_cancelled: CancelCheck,
    ) -> DownloadResult:
        if self._fail_with is not None:
            raise self._fail_with
        for marker, error_type in _MARKERS:
            if marker in request.url:
                raise error_type()

        root = request.output_dir or Path.cwd()
        extension = "m4a" if request.quality is QualityPreset.AUDIO else "mp4"

        if request.kind is JobKind.PLAYLIST:
            playlist = _fake_playlist(request.url)
            indices = _selected_indices(request.playlist_items, len(playlist.entries))
            if not indices:
                raise DownloadFailed("No playlist items matched that selection.")
            total = len(indices)
            folder = root / _safe_name(playlist.title)
            folder.mkdir(parents=True, exist_ok=True)
            paths: list[Path] = []
            for position, index in enumerate(indices, start=1):
                self._check(is_cancelled)
                entry = playlist.entries[index - 1]
                on_progress(
                    ProgressUpdate(
                        item_fraction=0.0,
                        overall_progress=(position - 1) / total * 100.0,
                        current_title=entry.title,
                        current_index=position,
                        total_items=total,
                    )
                )
                filename = f"{position:02d} - {_safe_name(entry.title)} [{entry.id}].{extension}"
                path = folder / filename
                path.write_bytes(f"fake media: {entry.title}\n".encode())
                paths.append(path)
                self._check(is_cancelled)
                on_progress(
                    ProgressUpdate(
                        item_fraction=1.0,
                        overall_progress=position / total * 100.0,
                        downloaded_bytes=position * 1024,
                        total_bytes=total * 1024,
                        current_title=entry.title,
                        current_index=position,
                        total_items=total,
                    )
                )
            return DownloadResult(paths=tuple(paths), title=playlist.title)

        video = _fake_video(request.url)
        self._check(is_cancelled)
        on_progress(
            ProgressUpdate(
                item_fraction=0.0,
                overall_progress=0.0,
                current_title=video.title,
                current_index=1,
                total_items=1,
            )
        )
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{_safe_name(video.title)} [{video.id}].{extension}"
        self._check(is_cancelled)
        path.write_bytes(b"fake media\n" * 128)
        on_progress(
            ProgressUpdate(
                item_fraction=1.0,
                overall_progress=100.0,
                downloaded_bytes=path.stat().st_size,
                total_bytes=path.stat().st_size,
                current_title=video.title,
                current_index=1,
                total_items=1,
            )
        )
        return DownloadResult(paths=(path,), title=video.title)

    def version(self) -> str:
        return "fake-2026.01.01"

    def ffmpeg_available(self) -> bool:
        return True


__all__ = ["DEFAULT_VIDEO_ID", "FakeDownloader"]
