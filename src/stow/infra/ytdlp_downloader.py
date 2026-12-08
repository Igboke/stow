from __future__ import annotations

import contextlib
import logging
import os
import shutil
import tempfile
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import yt_dlp
from yt_dlp import YoutubeDL

from stow.domain.enums import JobKind, QualityPreset
from stow.domain.errors import (
    AgeRestricted,
    BotCheck,
    DiskFull,
    DownloadCancelled,
    DownloadFailed,
    FfmpegMissing,
    Forbidden,
    FormatUnavailable,
    NoMedia,
    PrivateVideo,
    ResolveFailed,
    StowError,
    Unavailable,
    UnsupportedUrl,
    UpstreamTimeout,
)
from stow.domain.formats import build_presets, selector_for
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


def normalize_video(info: Mapping[str, Any], *, source_url: str | None = None) -> VideoInfo:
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
    webpage_url = (
        _text(info.get("webpage_url"))
        or _text(info.get("original_url"))
        or source_url
        or f"https://www.youtube.com/watch?v={video_id}"
    )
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


def _entry_url(
    raw: Mapping[str, Any],
    video_id: str | None,
    *,
    youtube_fallback: bool,
) -> str:
    url = _text(raw.get("webpage_url")) or _text(raw.get("url"))
    if url is not None and url.startswith(("http://", "https://")):
        return url
    if url is not None and "/" not in url and youtube_fallback:
        return f"https://www.youtube.com/watch?v={url}"
    if video_id is not None and youtube_fallback:
        return f"https://www.youtube.com/watch?v={video_id}"
    return ""


def normalize_playlist(
    info: Mapping[str, Any],
    *,
    limit: int = PLAYLIST_LIMIT,
    source_url: str | None = None,
) -> PlaylistInfo:
    raw_entries = info.get("entries")
    entries_raw: list[object] = list(raw_entries) if isinstance(raw_entries, list) else []
    page_url = _text(info.get("webpage_url")) or source_url or ""
    youtube_fallback = not page_url or "youtube.com" in page_url or "youtu.be" in page_url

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
                url=_entry_url(entry, video_id, youtube_fallback=youtube_fallback),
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
        webpage_url=page_url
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
    (
        (
            "no video could be found",
            "no video found",
            "no downloadable video",
            "no media found",
            "there are no videos",
        ),
        NoMedia,
    ),
    (("unsupported url", "no suitable extractor", "is not a valid url"), UnsupportedUrl),
    (
        (
            "requested format is not available",
            "requested downloading of video is not available",
            "no video formats found",
            "no formats found",
            "format is not available",
        ),
        FormatUnavailable,
    ),
    (("no space left", "enospc", "disk full", "not enough space"), DiskFull),
    (("403", "forbidden"), Forbidden),
    (("ffmpeg", "ffprobe"), FfmpegMissing),
    (("timed out", "timeout", "read operation timed out"), UpstreamTimeout),
)


def map_ytdlp_error(exc: BaseException, *, fallback: type[StowError] = ResolveFailed) -> StowError:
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
    return fallback()


class YtDlpDownloader:
    """The real download engine, backed by yt-dlp."""

    def __init__(
        self,
        *,
        ffmpeg_path: str | None = None,
        resolve_timeout: int = 30,
        cache_dir: Path | None = None,
        cookies_file: Path | None = None,
        default_cookies_file: Path | None = None,
    ) -> None:
        self._ffmpeg_path = ffmpeg_path
        self._resolve_timeout = resolve_timeout
        self._cache_dir = cache_dir
        self._cookies_file = Path(cookies_file) if cookies_file is not None else None
        self._default_cookies_file = (
            Path(default_cookies_file) if default_cookies_file is not None else None
        )
        self._announced_cookies = self._resolve_cookies_file()
        if self._announced_cookies is not None:
            log.info("Cookie file enabled: %s", self._announced_cookies)

    def _resolve_cookies_file(self) -> Path | None:
        """Return a cookie file that exists right now, if any.

        The default path is checked on every call so an import made through
        the Settings panel is used by the next job, without a restart. An
        explicit ``STOW_COOKIES_FILE`` stays authoritative when configured.
        """
        if self._cookies_file is not None:
            return self._cookies_file if self._cookies_file.is_file() else None
        candidate = self._default_cookies_file
        if candidate is not None and candidate.is_file():
            return candidate
        return None

    def version(self) -> str:
        return str(getattr(yt_dlp.version, "__version__", "unknown"))

    def ffmpeg_available(self) -> bool:
        if self._ffmpeg_path:
            return Path(self._ffmpeg_path).exists()
        return shutil.which("ffmpeg") is not None

    @contextlib.contextmanager
    def _cookie_snapshot(self) -> Iterator[str | None]:
        """Yield a disposable private copy of the operator's cookie file.

        yt-dlp writes refreshed cookies back to whatever file it is given, so
        passing the export directly would rewrite the user's only copy, fail on
        a read-only mount, and corrupt results when several jobs run at once.
        Each resolve or download gets its own snapshot instead.
        """
        source = self._resolve_cookies_file()
        if source is None:
            if self._cookies_file is None and self._default_cookies_file is not None:
                log.debug("No cookie file at %s", self._default_cookies_file)
            yield None
            return
        if source != self._announced_cookies:
            log.info("Cookie file enabled: %s", source)
            self._announced_cookies = source
        with tempfile.TemporaryDirectory(
            prefix="stow-cookies-", ignore_cleanup_errors=True
        ) as directory:
            snapshot = Path(directory) / "cookies.txt"
            try:
                shutil.copyfile(source, snapshot)
            except OSError as exc:
                log.warning(
                    "Cookie file unusable (%s): %s; continuing without cookies",
                    source,
                    exc,
                )
                yield None
                return
            with contextlib.suppress(OSError):
                # Best effort: Windows ignores POSIX modes, but the temp
                # directory is already user-private.
                os.chmod(snapshot, 0o600)
            yield str(snapshot)

    @contextlib.contextmanager
    def _open_ydl(self, options: dict[str, Any]) -> Iterator[YoutubeDL]:
        with self._cookie_snapshot() as cookiefile:
            merged = {**options, "cookiefile": cookiefile} if cookiefile else options
            with YoutubeDL(merged) as ydl:
                yield ydl

    def _base_options(self) -> dict[str, Any]:
        options: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "socket_timeout": self._resolve_timeout,
            "noprogress": True,
            # Route extractor diagnostics through Stow's logger instead of
            # letting yt-dlp write raw ERROR lines to stderr.
            "logger": _YtDlpLogger(),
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
            with self._open_ydl(options) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:  # yt-dlp uses a broad DownloadError hierarchy
            log.warning("yt-dlp resolve failed for %s: %s", url, exc)
            raise map_ytdlp_error(exc) from exc

        if not isinstance(info, Mapping):
            raise ResolveFailed()
        return info

    def _extract_any(self, url: str) -> Mapping[str, Any]:
        options = self._base_options()
        options["extract_flat"] = "in_playlist"
        options["playlistend"] = PLAYLIST_LIMIT + 1

        try:
            with self._open_ydl(options) as ydl:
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
            return normalize_playlist(info, source_url=url)
        return normalize_video(info, source_url=url)

    def resolve_any(self, url: str) -> VideoInfo | PlaylistInfo:
        info = self._extract_any(url)
        info_type = _text(info.get("_type"))
        is_playlist = info_type in {"playlist", "multi_video"} or isinstance(
            info.get("entries"), list
        )
        if is_playlist:
            return normalize_playlist(info, source_url=url)
        return normalize_video(info, source_url=url)

    def _download_options(
        self,
        request: DownloadRequest,
        hook: Any,
        postprocessor_hook: Any,
    ) -> dict[str, Any]:
        output_dir = request.output_dir or Path.cwd()
        output_dir.mkdir(parents=True, exist_ok=True)
        if request.kind is JobKind.PLAYLIST:
            template = (
                output_dir
                / "%(playlist_title)s"
                / "%(playlist_index)02d - %(title)s [%(id)s].%(ext)s"
            )
        else:
            template = output_dir / "%(title)s [%(id)s].%(ext)s"

        options: dict[str, Any] = {
            "outtmpl": str(template),
            "format": selector_for(request.quality, request.custom_format),
            "windowsfilenames": True,
            "trim_file_name": 120,
            "continuedl": True,
            "retries": 10,
            "fragment_retries": 10,
            "concurrent_fragment_downloads": 4,
            "ignoreerrors": request.kind is JobKind.PLAYLIST,
            "noplaylist": request.kind is JobKind.VIDEO,
            "yes_playlist": request.kind is JobKind.PLAYLIST,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "socket_timeout": self._resolve_timeout,
            "progress_hooks": [hook],
            "postprocessor_hooks": [postprocessor_hook],
            "logger": _YtDlpLogger(),
        }
        if request.playlist_items:
            options["playlist_items"] = request.playlist_items
        if request.quality is not QualityPreset.AUDIO:
            options["merge_output_format"] = "mp4"
        if request.options.write_thumbnail:
            options["writethumbnail"] = True

        postprocessors: list[dict[str, Any]] = []
        if request.quality is QualityPreset.AUDIO:
            postprocessors.append(
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "m4a",
                    "preferredquality": "0",
                }
            )
        if request.options.embed_metadata:
            postprocessors.append({"key": "FFmpegMetadata"})
        if postprocessors:
            options["postprocessors"] = postprocessors

        if request.options.skip_existing and request.archive_path is not None:
            request.archive_path.parent.mkdir(parents=True, exist_ok=True)
            options["download_archive"] = str(request.archive_path)

        if self._cache_dir is not None:
            options["cachedir"] = str(self._cache_dir)
        if self._ffmpeg_path:
            options["ffmpeg_location"] = self._ffmpeg_path
        return options

    def download(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback,
        is_cancelled: CancelCheck,
    ) -> DownloadResult:
        paths: list[Path] = []
        state: dict[str, str | None] = {"title": None}
        seen: set[Path] = set()

        def record_path(value: object) -> None:
            path = _media_path(value)
            if path is None or path in seen:
                return
            seen.add(path)
            paths.append(path)

        def hook(data: object) -> None:
            if is_cancelled():
                raise DownloadCancelled()
            payload = _mapping(data)
            if payload is None:
                return
            if payload.get("status") == "finished":
                record_path(payload.get("filename"))
            info = _mapping(payload.get("info_dict"))
            if info is not None:
                title = _text(info.get("title"))
                if title is not None:
                    state["title"] = title
                playlist_title = _text(info.get("playlist_title"))
                if playlist_title is not None:
                    state["playlist_title"] = playlist_title
            update = _progress_update(payload)
            if update is not None:
                on_progress(update)

        def postprocessor_hook(data: object) -> None:
            if is_cancelled():
                raise DownloadCancelled()
            payload = _mapping(data)
            if payload is None or payload.get("status") != "finished":
                return
            info = _mapping(payload.get("info_dict")) or {}
            record_path(info.get("filepath"))
            record_path(info.get("_filename"))
            record_path(payload.get("filepath"))

        options = self._download_options(request, hook, postprocessor_hook)
        try:
            with self._open_ydl(options) as ydl:
                ydl.download([request.url])
        except DownloadCancelled:
            raise
        except StowError:
            raise
        except Exception as exc:
            if _caused_by_cancellation(exc):
                raise DownloadCancelled() from exc
            log.warning("yt-dlp download failed for %s: %s", request.url, exc)
            raise map_ytdlp_error(exc, fallback=DownloadFailed) from exc

        if is_cancelled():
            raise DownloadCancelled()
        # Postprocessors replace intermediate files (for example, a downloaded
        # .webm is deleted after audio extraction), so only keep what survives.
        paths = [path for path in paths if path.is_file()]
        if not paths:
            raise DownloadFailed("No files were downloaded. Check the link and try again.")

        title = state.get("playlist_title") or state.get("title")
        return DownloadResult(paths=tuple(paths), title=title)


_MEDIA_SUFFIXES = frozenset(
    {
        ".mp4",
        ".mkv",
        ".webm",
        ".mov",
        ".avi",
        ".ts",
        ".m4a",
        ".mp3",
        ".opus",
        ".ogg",
        ".flac",
        ".wav",
        ".aac",
    }
)


def _media_path(value: object) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if path.suffix.lower() not in _MEDIA_SUFFIXES:
        return None
    try:
        resolved = path.expanduser().resolve()
    except OSError:
        return None
    if not resolved.is_file():
        return None
    return resolved


def _caused_by_cancellation(exc: BaseException) -> bool:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, DownloadCancelled):
            return True
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return False


def _progress_update(data: Mapping[str, Any]) -> ProgressUpdate | None:
    info = _mapping(data.get("info_dict")) or {}
    downloaded = _as_int(data.get("downloaded_bytes"))
    total = _as_int(data.get("total_bytes")) or _as_int(data.get("total_bytes_estimate"))
    fraction: float | None = None
    if downloaded is not None and total:
        fraction = max(0.0, min(downloaded / total, 1.0))

    index = (
        _as_int(info.get("playlist_autonumber"))
        or _as_int(data.get("playlist_index"))
        or _as_int(info.get("playlist_index"))
    )
    total_items = (
        _as_int(info.get("n_entries"))
        or _as_int(data.get("playlist_count"))
        or _as_int(info.get("playlist_count"))
    )

    overall: float | None = None
    if index is not None and total_items and fraction is not None:
        overall = ((index - 1) + fraction) / total_items * 100.0
    elif fraction is not None:
        overall = fraction * 100.0

    title = _text(info.get("title")) or _text(data.get("title"))
    update = ProgressUpdate(
        item_fraction=fraction,
        overall_progress=overall,
        downloaded_bytes=downloaded,
        total_bytes=total,
        speed=_as_int(data.get("speed")),
        eta=_as_int(data.get("eta")),
        current_title=title,
        current_index=index if total_items else None,
        total_items=total_items,
    )
    if all(
        value is None
        for value in (
            update.overall_progress,
            update.downloaded_bytes,
            update.speed,
            update.current_title,
        )
    ):
        return None
    return update


class _YtDlpLogger:
    """Forward yt-dlp diagnostics into the application log."""

    def debug(self, message: str) -> None:
        log.debug("yt-dlp: %s", message)

    def info(self, message: str) -> None:
        log.debug("yt-dlp: %s", message)

    def warning(self, message: str) -> None:
        log.warning("yt-dlp: %s", message)

    def error(self, message: str) -> None:
        log.error("yt-dlp: %s", message)


__all__ = [
    "PLAYLIST_LIMIT",
    "YtDlpDownloader",
    "best_thumbnail",
    "map_ytdlp_error",
    "normalize_format",
    "normalize_playlist",
    "normalize_video",
]
