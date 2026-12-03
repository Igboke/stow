from __future__ import annotations

import logging
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yt_dlp
from yt_dlp import YoutubeDL

from stow.domain.enums import JobKind
from stow.domain.errors import (
    AgeRestricted,
    BotCheck,
    FfmpegMissing,
    Forbidden,
    PrivateVideo,
    ResolveFailed,
    StowError,
    Unavailable,
    UnsupportedUrl,
    UpstreamTimeout,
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

log = logging.getLogger(__name__)

PLAYLIST_LIMIT = 500


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            return int(stripped)
    return None


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _mapping(value: object) -> Mapping[str, Any] | None:
    return value if isinstance(value, Mapping) else None


def best_thumbnail(container: Mapping[str, Any]) -> str | None:
    """Choose the largest thumbnail, falling back to the single URL."""
    thumbnails = container.get("thumbnails")
    best_url: str | None = None
    best_score = -1
    if isinstance(thumbnails, list):
        for raw in thumbnails:
            thumb = _mapping(raw)
            if thumb is None:
                continue
            url = _text(thumb.get("url"))
            if url is None:
                continue
            width = _as_int(thumb.get("width")) or 0
            height = _as_int(thumb.get("height")) or 0
            score = width * height
            if score >= best_score:
                best_url = url
                best_score = score
    if best_url is not None:
        return best_url
    return _text(container.get("thumbnail"))


def normalize_format(raw: Mapping[str, Any]) -> FormatInfo | None:
    fmt_id = _text(raw.get("format_id")) or _text(raw.get("id"))
    ext = _text(raw.get("ext"))
    if fmt_id is None or ext is None:
        return None
    filesize = _as_int(raw.get("filesize"))
    if filesize is None:
        filesize = _as_int(raw.get("filesize_approx"))
    return FormatInfo(
        id=fmt_id,
        ext=ext,
        resolution=_text(raw.get("resolution")),
        height=_as_int(raw.get("height")),
        fps=_as_float(raw.get("fps")),
        vcodec=_text(raw.get("vcodec")),
        acodec=_text(raw.get("acodec")),
        filesize=filesize,
        note=_text(raw.get("format_note")),
    )


def normalize_video(info: Mapping[str, Any]) -> VideoInfo:
    raw_formats = info.get("formats")
    formats: list[FormatInfo] = []
    if isinstance(raw_formats, list):
        for raw in raw_formats:
            fmt = _mapping(raw)
            if fmt is None:
                continue
            normalized = normalize_format(fmt)
            if normalized is not None and (
                normalized.is_audio_only or normalized.is_video_only or normalized.is_progressive
            ):
                formats.append(normalized)

    video_id = _text(info.get("id")) or ""
    webpage_url = _text(info.get("webpage_url")) or f"https://www.youtube.com/watch?v={video_id}"
    channel = (
        _text(info.get("uploader")) or _text(info.get("channel")) or _text(info.get("creator"))
    )

    return VideoInfo(
        id=video_id,
        title=_text(info.get("title")) or "Untitled",
        channel=channel,
        duration=_as_int(info.get("duration")),
        thumbnail=best_thumbnail(info),
        webpage_url=webpage_url,
        formats=tuple(formats),
        presets=build_presets(tuple(formats)),
        is_live=bool(info.get("is_live")),
        age_limit=_as_int(info.get("age_limit")) or 0,
    )


def _entry_url(raw: Mapping[str, Any], video_id: str | None) -> str:
    url = _text(raw.get("webpage_url")) or _text(raw.get("url"))
    if url is not None and url.startswith(("http://", "https://")):
        return url
    if url is not None and "/" not in url:
        return f"https://www.youtube.com/watch?v={url}"
    if video_id is not None:
        return f"https://www.youtube.com/watch?v={video_id}"
    return ""


def normalize_playlist(info: Mapping[str, Any], *, limit: int = PLAYLIST_LIMIT) -> PlaylistInfo:
    raw_entries = info.get("entries")
    entries_raw: list[object] = list(raw_entries) if isinstance(raw_entries, list) else []

    entries: list[PlaylistEntry] = []
    truncated = False
    for position, raw in enumerate(entries_raw, start=1):
        entry = _mapping(raw)
        if entry is None:
            continue
        if len(entries) >= limit:
            truncated = True
            break

        video_id = _text(entry.get("id"))
        index = _as_int(entry.get("playlist_index")) or position
        entries.append(
            PlaylistEntry(
                index=index,
                id=video_id or "",
                title=_text(entry.get("title")) or "Untitled",
                duration=_as_int(entry.get("duration")),
                thumbnail=best_thumbnail(entry),
                url=_entry_url(entry, video_id),
            )
        )

    declared_count = _as_int(info.get("playlist_count"))
    total = max(declared_count or 0, len(entries_raw))
    if declared_count is not None and declared_count > limit:
        truncated = True
    if len(entries_raw) > limit:
        truncated = True

    durations = [entry.duration for entry in entries if entry.duration is not None]
    duration = _as_int(info.get("duration"))
    if duration is None and durations:
        duration = sum(durations)

    thumbnail = best_thumbnail(info)
    if thumbnail is None and entries:
        thumbnail = entries[0].thumbnail

    return PlaylistInfo(
        id=_text(info.get("id")) or "",
        title=_text(info.get("title")) or "Untitled playlist",
        channel=(
            _text(info.get("uploader")) or _text(info.get("channel")) or _text(info.get("creator"))
        ),
        count=max(total, len(entries)),
        duration=duration,
        thumbnail=thumbnail,
        webpage_url=_text(info.get("webpage_url"))
        or f"https://www.youtube.com/playlist?list={_text(info.get('id')) or ''}",
        entries=tuple(entries),
        truncated=truncated,
    )


_ERROR_MARKERS: tuple[tuple[tuple[str, ...], type[StowError]], ...] = (
    (
        ("age-restricted", "age restricted", "confirm your age", "age check"),
        AgeRestricted,
    ),
    (
        (
            "private video",
            "video is private",
            "playlist is private",
            "members-only",
            "members only",
            "join this channel",
            "channel's members",
        ),
        PrivateVideo,
    ),
    (
        ("not a bot", "sign in to confirm", "confirm you're not a bot", "bot check"),
        BotCheck,
    ),
    (
        (
            "video unavailable",
            "this video is unavailable",
            "does not exist",
            "no longer available",
            "has been removed",
            "playlist does not exist",
        ),
        Unavailable,
    ),
    (("unsupported url", "no suitable extractor", "is not a valid url"), UnsupportedUrl),
    (("403", "forbidden"), Forbidden),
    (("ffmpeg", "ffprobe"), FfmpegMissing),
    (("timed out", "timeout", "read operation timed out"), UpstreamTimeout),
)


def map_ytdlp_error(exc: BaseException) -> StowError:
    """Translate a yt-dlp failure into a user-safe Stow error.

    The raw message is logged by the caller, never returned to the browser:
    yt-dlp messages can include URLs, paths, and extractor internals.
    """
    parts = [str(exc)]
    cause = exc.__cause__ or exc.__context__
    if cause is not None:
        parts.append(str(cause))
    message = " ".join(parts).lower()

    for markers, error_type in _ERROR_MARKERS:
        if any(marker in message for marker in markers):
            return error_type()
    return ResolveFailed()


class YtDlpDownloader:
    """The real download engine, backed by yt-dlp."""

    def __init__(
        self,
        *,
        ffmpeg_path: str | None = None,
        resolve_timeout: int = 30,
        cache_dir: Path | None = None,
    ) -> None:
        self._ffmpeg_path = ffmpeg_path
        self._resolve_timeout = resolve_timeout
        self._cache_dir = cache_dir

    def version(self) -> str:
        return str(getattr(yt_dlp.version, "__version__", "unknown"))

    def ffmpeg_available(self) -> bool:
        if self._ffmpeg_path:
            return Path(self._ffmpeg_path).exists()
        return shutil.which("ffmpeg") is not None

    def _base_options(self) -> dict[str, Any]:
        options: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "socket_timeout": self._resolve_timeout,
            "noprogress": True,
        }
        if self._cache_dir is not None:
            options["cachedir"] = str(self._cache_dir)
        if self._ffmpeg_path:
            options["ffmpeg_location"] = self._ffmpeg_path
        return options

    def _extract(self, url: str, kind: JobKind) -> Mapping[str, Any]:
        options = self._base_options()
        if kind is JobKind.PLAYLIST:
            options["extract_flat"] = "in_playlist"
            options["playlistend"] = PLAYLIST_LIMIT + 1
        else:
            options["noplaylist"] = True

        try:
            with YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:  # yt-dlp uses a broad DownloadError hierarchy
            log.warning("yt-dlp resolve failed for %s: %s", url, exc)
            raise map_ytdlp_error(exc) from exc

        if not isinstance(info, Mapping):
            raise ResolveFailed()
        return info

    def resolve(self, url: str, kind: JobKind) -> VideoInfo | PlaylistInfo:
        info = self._extract(url, kind)
        if kind is JobKind.PLAYLIST:
            return normalize_playlist(info)
        return normalize_video(info)

    def download(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback,
        is_cancelled: CancelCheck,
    ) -> DownloadResult:  # pragma: no cover - implemented in Milestone 3
        raise NotImplementedError("Downloading is implemented in Milestone 3.")


__all__ = [
    "PLAYLIST_LIMIT",
    "YtDlpDownloader",
    "best_thumbnail",
    "map_ytdlp_error",
    "normalize_format",
    "normalize_playlist",
    "normalize_video",
]
