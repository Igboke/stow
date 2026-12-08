from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from yt_dlp.utils import DownloadError

from stow.domain.enums import JobKind
from stow.domain.errors import (
    AgeRestricted,
    BotCheck,
    FfmpegMissing,
    Forbidden,
    FormatUnavailable,
    NoMedia,
    PrivateVideo,
    ResolveFailed,
    Unavailable,
    UnsupportedUrl,
    UpstreamTimeout,
)
from stow.infra import ytdlp_downloader
from stow.infra.ytdlp_downloader import (
    YtDlpDownloader,
    best_thumbnail,
    map_ytdlp_error,
    normalize_format,
    normalize_playlist,
    normalize_video,
)

VIDEO_INFO: dict[str, Any] = {
    "id": "dQw4w9WgXcQ",
    "title": "A video title",
    "uploader": "A channel",
    "duration": 724.9,
    "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/default.jpg",
    "thumbnails": [
        {"url": "https://img/low.jpg", "width": 120, "height": 90},
        {"url": "https://img/high.jpg", "width": 1280, "height": 720},
    ],
    "webpage_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "is_live": False,
    "age_limit": 0,
    "formats": [
        {
            "format_id": "137",
            "ext": "mp4",
            "resolution": "1920x1080",
            "height": 1080,
            "fps": 30,
            "vcodec": "avc1.640028",
            "acodec": "none",
            "filesize": 150_000_000,
            "format_note": "1080p video only",
        },
        {
            "format_id": "140",
            "ext": "m4a",
            "vcodec": "none",
            "acodec": "mp4a.40.2",
            "filesize_approx": 12_000_000,
            "format_note": "medium audio",
        },
        {"ext": "mp4", "vcodec": "avc1"},
        {"format_id": "sb0", "ext": "mhtml", "vcodec": "none", "acodec": "none"},
    ],
}


def test_normalize_video() -> None:
    video = normalize_video(VIDEO_INFO)
    assert video.id == "dQw4w9WgXcQ"
    assert video.title == "A video title"
    assert video.channel == "A channel"
    assert video.duration == 724
    assert video.thumbnail == "https://img/high.jpg"
    assert video.webpage_url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert len(video.formats) == 2
    assert video.formats[0].filesize == 150_000_000
    assert video.formats[1].filesize == 12_000_000
    assert video.formats[1].is_audio_only
    assert video.formats[0].is_video_only
    # Storyboards and formats without a usable codec are dropped.
    assert [fmt.id for fmt in video.formats] == ["137", "140"]
    assert [preset.id.value for preset in video.presets] == [
        "best",
        "1080",
        "720",
        "480",
        "audio",
        "custom",
    ]
    assert video.presets[0].filesize == 162_000_000


def test_normalize_video_fallbacks() -> None:
    video = normalize_video({"id": "abc", "formats": []})
    assert video.title == "Untitled"
    assert video.channel is None
    assert video.duration is None
    assert video.thumbnail is None
    assert video.webpage_url == "https://www.youtube.com/watch?v=abc"
    assert video.formats == ()


def test_normalize_video_uses_channel_and_creator_fallbacks() -> None:
    assert normalize_video({"channel": "Channel"}).channel == "Channel"
    assert normalize_video({"creator": "Creator"}).channel == "Creator"


def test_best_thumbnail_falls_back_to_single_url() -> None:
    assert best_thumbnail({"thumbnail": "https://img/one.jpg"}) == "https://img/one.jpg"
    assert best_thumbnail({}) is None


def test_normalize_format_requires_id_and_ext() -> None:
    assert normalize_format({"format_id": "137", "ext": "mp4"}) is not None
    assert normalize_format({"id": "137", "ext": "mp4"}) is not None
    assert normalize_format({"format_id": "137"}) is None
    assert normalize_format({"ext": "mp4"}) is None


PLAYLIST_INFO: dict[str, Any] = {
    "id": "PLabcdefghijklmnopqrstuvwxyz012345",
    "title": "Playlist title",
    "uploader": "Channel name",
    "playlist_count": 3,
    "webpage_url": "https://www.youtube.com/playlist?list=PLabcdefghijklmnopqrstuvwxyz012345",
    "thumbnails": [
        {"url": "https://img/playlist.jpg", "width": 640, "height": 360},
    ],
    "entries": [
        {
            "id": "aaaaaaaaaaa",
            "title": "First",
            "duration": 60,
            "thumbnails": [{"url": "https://img/one.jpg", "width": 320, "height": 180}],
        },
        None,
        {
            "id": "bbbbbbbbbbb",
            "title": "Second",
            "duration": 30,
            "playlist_index": 2,
            "url": "https://www.youtube.com/watch?v=bbbbbbbbbbb",
        },
        {
            "id": "ccccccccccc",
            "title": "Third",
            "duration": None,
            "url": "https://www.youtube.com/watch?v=ccccccccccc",
        },
    ],
}


def test_normalize_playlist() -> None:
    playlist = normalize_playlist(PLAYLIST_INFO)
    assert playlist.id == "PLabcdefghijklmnopqrstuvwxyz012345"
    assert playlist.title == "Playlist title"
    assert playlist.channel == "Channel name"
    assert playlist.count == 4
    assert playlist.duration == 90
    assert playlist.thumbnail == "https://img/playlist.jpg"
    assert playlist.truncated is False
    assert len(playlist.entries) == 3
    assert [entry.index for entry in playlist.entries] == [1, 2, 4]
    assert playlist.entries[0].thumbnail == "https://img/one.jpg"
    assert playlist.entries[1].url == "https://www.youtube.com/watch?v=bbbbbbbbbbb"
    assert playlist.entries[2].url == "https://www.youtube.com/watch?v=ccccccccccc"


def test_normalize_playlist_builds_url_from_bare_id() -> None:
    info = {
        "id": "PL1",
        "title": "P",
        "entries": [{"id": "abc", "title": "T", "url": "abc"}],
    }
    playlist = normalize_playlist(info)
    assert playlist.entries[0].url == "https://www.youtube.com/watch?v=abc"
    assert playlist.count == 1
    assert playlist.duration is None


def test_normalize_playlist_truncates() -> None:
    info = {
        "id": "PL1",
        "title": "Big playlist",
        "playlist_count": 600,
        "entries": [{"id": f"v{i}", "title": f"Video {i}", "duration": 10} for i in range(501)],
    }
    playlist = normalize_playlist(info)
    assert len(playlist.entries) == 500
    assert playlist.truncated is True
    assert playlist.count == 600
    assert playlist.duration == 5000


def test_normalize_playlist_honors_custom_limit() -> None:
    info = {
        "id": "PL1",
        "title": "P",
        "playlist_count": 10,
        "entries": [{"id": f"v{i}", "title": f"V{i}"} for i in range(10)],
    }
    playlist = normalize_playlist(info, limit=3)
    assert len(playlist.entries) == 3
    assert playlist.truncated is True
    assert playlist.count == 10


def test_normalize_playlist_empty() -> None:
    playlist = normalize_playlist({"id": "PL1"})
    assert playlist.title == "Untitled playlist"
    assert playlist.count == 0
    assert playlist.entries == ()
    assert playlist.duration is None
    assert playlist.webpage_url == "https://www.youtube.com/playlist?list=PL1"


@pytest.mark.parametrize(
    ("message", "error_type"),
    [
        ("ERROR: Private video. Sign in if you have access.", PrivateVideo),
        ("This playlist is private", PrivateVideo),
        ("Join this channel to get access", PrivateVideo),
        ("Sign in to confirm you're not a bot", BotCheck),
        ("Video unavailable", Unavailable),
        ("This playlist does not exist", Unavailable),
        ("This video is age-restricted", AgeRestricted),
        ("HTTP Error 403: Forbidden", Forbidden),
        ("Unsupported URL: https://example.com", UnsupportedUrl),
        (
            "ERROR: [twitter] 123: No video could be found in this tweet",
            NoMedia,
        ),
        (
            "ERROR: [twitter] 123: Requested format is not available. "
            "Use --list-formats for a list of available formats",
            FormatUnavailable,
        ),
        ("ffmpeg not found", FfmpegMissing),
        ("Read operation timed out", UpstreamTimeout),
        ("Something exploded", ResolveFailed),
    ],
)
def test_map_ytdlp_error(message: str, error_type: type[Exception]) -> None:
    assert isinstance(map_ytdlp_error(DownloadError(message)), error_type)


def test_error_mapping_reads_cause() -> None:
    try:
        try:
            raise OSError("timed out")
        except OSError as cause:
            raise DownloadError("unable to download") from cause
    except DownloadError as exc:
        assert isinstance(map_ytdlp_error(exc), UpstreamTimeout)


def test_new_error_hints_are_user_actionable() -> None:
    no_media = map_ytdlp_error(DownloadError("No video could be found in this tweet"))
    assert isinstance(no_media, NoMedia)
    assert no_media.hint is not None
    assert "signed-in session" in no_media.hint

    fmt = map_ytdlp_error(DownloadError("Requested format is not available"))
    assert isinstance(fmt, FormatUnavailable)
    assert fmt.hint is not None
    assert "Best available" in fmt.hint


def test_version_and_ffmpeg_detection() -> None:
    downloader = YtDlpDownloader()
    assert isinstance(downloader.version(), str)
    assert downloader.version()
    assert YtDlpDownloader(ffmpeg_path="/nonexistent/ffmpeg").ffmpeg_available() is False
    import sys

    assert YtDlpDownloader(ffmpeg_path=sys.executable).ffmpeg_available() is True


def test_resolve_dispatches_on_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    downloader = YtDlpDownloader()
    seen: list[tuple[str, JobKind]] = []

    def fake_extract(url: str, kind: JobKind) -> dict[str, Any]:
        seen.append((url, kind))
        return VIDEO_INFO if kind is JobKind.VIDEO else PLAYLIST_INFO

    monkeypatch.setattr(downloader, "_extract", fake_extract)
    video = downloader.resolve("https://www.youtube.com/watch?v=dQw4w9WgXcQ", JobKind.VIDEO)
    playlist = downloader.resolve("https://www.youtube.com/playlist?list=PL1", JobKind.PLAYLIST)
    assert video.title == "A video title"
    assert playlist.title == "Playlist title"
    assert seen == [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", JobKind.VIDEO),
        ("https://www.youtube.com/playlist?list=PL1", JobKind.PLAYLIST),
    ]


def test_normalize_video_keeps_x_formats_without_codec_fields() -> None:
    info = {
        "id": "2129536793515077632",
        "title": "X video",
        "formats": [
            {
                "format_id": "hls-audio-128000-Audio",
                "ext": "mp4",
                "resolution": "audio only",
                "vcodec": "none",
                "acodec": None,
                "filesize_approx": 1_600_000,
            },
            {
                "format_id": "http-2176",
                "ext": "mp4",
                "resolution": "720x1280",
                "height": 1280,
                "vcodec": None,
                "acodec": None,
                "filesize_approx": 27_000_000,
            },
            {
                "format_id": "hls-948",
                "ext": "mp4",
                "resolution": "720x1280",
                "height": 1280,
                "vcodec": "avc1.640020",
                "acodec": "none",
            },
        ],
    }
    video = normalize_video(info)
    by_id = {fmt.id: fmt for fmt in video.formats}
    assert set(by_id) == {"hls-audio-128000-Audio", "http-2176", "hls-948"}
    assert by_id["hls-audio-128000-Audio"].is_audio_only
    assert by_id["http-2176"].is_progressive
    assert by_id["hls-948"].is_video_only
    best = next(preset for preset in video.presets if preset.id.value == "best")
    assert best.filesize == 28_600_000


def test_resolve_options_route_ytdlp_logs_through_stow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class FakeYoutubeDL:
        def __init__(self, options: dict[str, Any]) -> None:
            captured.update(options)

        def __enter__(self) -> FakeYoutubeDL:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict[str, Any]:
            return VIDEO_INFO

    monkeypatch.setattr(ytdlp_downloader, "YoutubeDL", FakeYoutubeDL)
    YtDlpDownloader()._extract("https://vimeo.com/123", JobKind.VIDEO)
    assert captured["logger"] is not None


def test_normalize_video_uses_source_url_for_non_youtube() -> None:
    video = normalize_video({"id": "abc", "title": "V"}, source_url="https://vimeo.com/abc")
    assert video.webpage_url == "https://vimeo.com/abc"


def test_normalize_playlist_uses_source_url_for_non_youtube() -> None:
    playlist = normalize_playlist(
        {
            "id": "P1",
            "title": "P",
            "entries": [{"id": "abc", "title": "T", "url": "abc"}],
        },
        source_url="https://vimeo.com/playlist/1",
    )
    assert playlist.webpage_url == "https://vimeo.com/playlist/1"
    assert playlist.entries[0].url == ""


def test_resolve_any_detects_video_and_playlist(monkeypatch: pytest.MonkeyPatch) -> None:
    downloader = YtDlpDownloader()
    monkeypatch.setattr(
        downloader,
        "_extract_any",
        lambda url: PLAYLIST_INFO if "playlist" in url else VIDEO_INFO,
    )

    video = downloader.resolve_any("https://vimeo.com/123")
    playlist = downloader.resolve_any("https://vimeo.com/playlist/123")
    assert video.title == "A video title"
    assert playlist.title == "Playlist title"


COOKIE_TEXT = "# Netscape HTTP Cookie File\n.x.com\tTRUE\t/\tTRUE\t0\tauth_token\tsecret\n"


def capturing_ydl(captured: dict[str, Any]) -> type:
    """Build a YoutubeDL stand-in that records the options it receives."""

    class FakeYoutubeDL:
        def __init__(self, options: dict[str, Any]) -> None:
            captured["options"] = options
            captured["cookiefile"] = options.get("cookiefile")
            if captured["cookiefile"] is not None:
                path = Path(captured["cookiefile"])
                captured["snapshot_text"] = path.read_text(encoding="utf-8")
                captured["snapshot_mode"] = path.stat().st_mode & 0o777
                captured["snapshot_exists_during"] = path.exists()

        def __enter__(self) -> FakeYoutubeDL:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict[str, Any]:
            return VIDEO_INFO

    return FakeYoutubeDL


def test_cookies_are_passed_as_a_disposable_snapshot(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: dict[str, Any] = {}
    source = tmp_path / "cookies.txt"
    source.write_text(COOKIE_TEXT, encoding="utf-8")

    monkeypatch.setattr(ytdlp_downloader, "YoutubeDL", capturing_ydl(captured))
    YtDlpDownloader(cookies_file=source)._extract("https://x.com/a/status/1", JobKind.VIDEO)

    snapshot = Path(captured["cookiefile"])
    assert snapshot != source
    assert captured["snapshot_text"] == COOKIE_TEXT
    assert captured["snapshot_exists_during"] is True
    assert snapshot.exists() is False
    # The user's export is never handed to yt-dlp, so it is never rewritten.
    assert source.read_text(encoding="utf-8") == COOKIE_TEXT


def test_cookie_snapshot_is_private(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    if os.name != "posix":
        pytest.skip("POSIX file modes are not meaningful on this platform")
    captured: dict[str, Any] = {}
    source = tmp_path / "cookies.txt"
    source.write_text(COOKIE_TEXT, encoding="utf-8")

    monkeypatch.setattr(ytdlp_downloader, "YoutubeDL", capturing_ydl(captured))
    YtDlpDownloader(cookies_file=source)._extract("https://x.com/a/status/1", JobKind.VIDEO)
    assert captured["snapshot_mode"] == 0o600


def test_read_only_cookie_file_still_resolves(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    if os.name != "posix":
        pytest.skip("POSIX file modes are not meaningful on this platform")
    captured: dict[str, Any] = {}
    source = tmp_path / "cookies.txt"
    source.write_text(COOKIE_TEXT, encoding="utf-8")
    source.chmod(0o400)
    try:
        monkeypatch.setattr(ytdlp_downloader, "YoutubeDL", capturing_ydl(captured))
        YtDlpDownloader(cookies_file=source)._extract("https://x.com/a/status/1", JobKind.VIDEO)
    finally:
        source.chmod(0o600)
    assert captured["snapshot_text"] == COOKIE_TEXT


def test_missing_cookie_file_degrades_to_no_cookies(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: dict[str, Any] = {}
    source = tmp_path / "cookies.txt"
    source.write_text(COOKIE_TEXT, encoding="utf-8")
    downloader = YtDlpDownloader(cookies_file=source)
    source.unlink()

    monkeypatch.setattr(ytdlp_downloader, "YoutubeDL", capturing_ydl(captured))
    info = downloader._extract("https://x.com/a/status/1", JobKind.VIDEO)

    assert info["id"] == VIDEO_INFO["id"]
    assert "cookiefile" not in captured["options"]


def test_no_cookie_file_means_no_cookiefile_option(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    monkeypatch.setattr(ytdlp_downloader, "YoutubeDL", capturing_ydl(captured))
    YtDlpDownloader()._extract("https://x.com/a/status/1", JobKind.VIDEO)
    assert "cookiefile" not in captured["options"]


def test_default_cookie_file_is_picked_up_without_a_restart(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: dict[str, Any] = {}
    default = tmp_path / "cookies.txt"
    downloader = YtDlpDownloader(default_cookies_file=default)

    monkeypatch.setattr(ytdlp_downloader, "YoutubeDL", capturing_ydl(captured))
    downloader._extract("https://x.com/a/status/1", JobKind.VIDEO)
    assert "cookiefile" not in captured["options"]

    default.write_text(COOKIE_TEXT, encoding="utf-8")
    downloader._extract("https://x.com/a/status/1", JobKind.VIDEO)
    assert captured["snapshot_text"] == COOKIE_TEXT


def test_missing_default_cookie_file_is_quiet(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    captured: dict[str, Any] = {}
    downloader = YtDlpDownloader(default_cookies_file=tmp_path / "cookies.txt")
    monkeypatch.setattr(ytdlp_downloader, "YoutubeDL", capturing_ydl(captured))
    with caplog.at_level("DEBUG"):
        downloader._extract("https://x.com/a/status/1", JobKind.VIDEO)
    assert "cookiefile" not in captured["options"]
    assert any(record.levelname == "DEBUG" for record in caplog.records)
    assert all(record.levelname != "WARNING" for record in caplog.records)
