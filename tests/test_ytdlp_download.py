from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import pytest

from stow.domain.enums import JobKind, QualityPreset
from stow.domain.errors import (
    DiskFull,
    DownloadCancelled,
    DownloadFailed,
    FormatUnavailable,
    ResolveFailed,
)
from stow.domain.models import DownloadOptions, DownloadRequest, ProgressUpdate
from stow.infra import ytdlp_downloader
from stow.infra.ytdlp_downloader import YtDlpDownloader, map_ytdlp_error


class FakeYoutubeDL:
    behavior: ClassVar[Callable[[FakeYoutubeDL], None] | None] = None
    last_options: ClassVar[dict[str, Any]] = {}
    last_urls: ClassVar[list[str]] = []

    def __init__(self, options: dict[str, Any]) -> None:
        self.options = options
        FakeYoutubeDL.last_options = options

    def __enter__(self) -> FakeYoutubeDL:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def download(self, urls: list[str]) -> None:
        FakeYoutubeDL.last_urls = urls
        assert FakeYoutubeDL.behavior is not None
        FakeYoutubeDL.behavior(self)


def install_fake(
    monkeypatch: pytest.MonkeyPatch,
    behavior: Callable[[FakeYoutubeDL], None],
) -> None:
    FakeYoutubeDL.behavior = behavior
    FakeYoutubeDL.last_options = {}
    FakeYoutubeDL.last_urls = []
    monkeypatch.setattr(ytdlp_downloader, "YoutubeDL", FakeYoutubeDL)


def make_request(tmp_path: Path, **overrides: Any) -> DownloadRequest:
    values: dict[str, Any] = {
        "url": "https://www.youtube.com/watch?v=abc",
        "kind": JobKind.VIDEO,
        "quality": QualityPreset.BEST,
        "job_id": "job1",
        "output_dir": tmp_path,
        "archive_path": tmp_path / "archives" / "job1.txt",
    }
    values.update(overrides)
    return DownloadRequest(**values)


def test_download_video_options_and_result(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    media = tmp_path / "Video [abc].mp4"

    def behavior(fake: FakeYoutubeDL) -> None:
        media.write_bytes(b"video")
        hook = fake.options["progress_hooks"][0]
        hook(
            {
                "status": "downloading",
                "downloaded_bytes": 50,
                "total_bytes": 100,
                "speed": 10,
                "eta": 5,
                "info_dict": {"title": "Video"},
            }
        )
        hook({"status": "finished", "filename": str(media), "info_dict": {}})

    install_fake(monkeypatch, behavior)
    progress: list[ProgressUpdate] = []
    result = YtDlpDownloader().download(make_request(tmp_path), progress.append, lambda: False)

    assert result.paths == (media,)
    assert result.title == "Video"
    assert FakeYoutubeDL.last_urls == ["https://www.youtube.com/watch?v=abc"]
    assert FakeYoutubeDL.last_options["noplaylist"] is True
    assert FakeYoutubeDL.last_options["ignoreerrors"] is False
    assert FakeYoutubeDL.last_options["format"] == "bestvideo+bestaudio/best"
    assert FakeYoutubeDL.last_options["merge_output_format"] == "mp4"
    assert FakeYoutubeDL.last_options["download_archive"] == str(tmp_path / "archives" / "job1.txt")
    assert progress[0].overall_progress == 50.0
    assert progress[0].current_title == "Video"
    assert progress[0].speed == 10


def test_playlist_options_and_progress_aggregation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    folder = tmp_path / "My playlist"
    second = folder / "02 - Second [b].mp4"

    def behavior(fake: FakeYoutubeDL) -> None:
        folder.mkdir()
        second.write_bytes(b"2")
        hook = fake.options["progress_hooks"][0]
        hook(
            {
                "status": "downloading",
                "downloaded_bytes": 50,
                "total_bytes": 100,
                "info_dict": {
                    "title": "Second",
                    "playlist_title": "My playlist",
                    "playlist_autonumber": 2,
                    "n_entries": 2,
                },
            }
        )
        fake.options["postprocessor_hooks"][0](
            {
                "status": "finished",
                "info_dict": {"filepath": str(second), "title": "Second"},
            }
        )

    install_fake(monkeypatch, behavior)
    progress: list[ProgressUpdate] = []
    request = make_request(
        tmp_path,
        kind=JobKind.PLAYLIST,
        url="https://www.youtube.com/playlist?list=PL1",
        playlist_items="2,4",
    )
    result = YtDlpDownloader().download(request, progress.append, lambda: False)

    assert result.paths == (second,)
    assert result.title == "My playlist"
    assert FakeYoutubeDL.last_options["noplaylist"] is False
    assert FakeYoutubeDL.last_options["yes_playlist"] is True
    assert FakeYoutubeDL.last_options["ignoreerrors"] is True
    assert FakeYoutubeDL.last_options["playlist_items"] == "2,4"
    assert FakeYoutubeDL.last_options["outtmpl"].endswith(
        "%(playlist_index)02d - %(title)s [%(id)s].%(ext)s"
    )
    assert progress[0].overall_progress == 75.0
    assert progress[0].current_index == 2
    assert progress[0].total_items == 2


def test_audio_options_and_postprocessor(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    media = tmp_path / "Audio [abc].m4a"

    def behavior(fake: FakeYoutubeDL) -> None:
        media.write_bytes(b"audio")
        fake.options["postprocessor_hooks"][0](
            {"status": "finished", "info_dict": {"filepath": str(media)}}
        )

    install_fake(monkeypatch, behavior)
    request = make_request(
        tmp_path,
        quality=QualityPreset.AUDIO,
        options=DownloadOptions(embed_metadata=True),
    )
    result = YtDlpDownloader().download(request, lambda update: None, lambda: False)

    assert result.paths == (media,)
    assert FakeYoutubeDL.last_options["format"] == "bestaudio/best"
    assert "merge_output_format" not in FakeYoutubeDL.last_options
    assert FakeYoutubeDL.last_options["postprocessors"] == [
        {
            "key": "FFmpegExtractAudio",
            "preferredcodec": "m4a",
            "preferredquality": "0",
        },
        {"key": "FFmpegMetadata"},
    ]


def test_custom_format_is_used(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    media = tmp_path / "Custom [abc].mp4"

    def behavior(fake: FakeYoutubeDL) -> None:
        media.write_bytes(b"custom")
        fake.options["progress_hooks"][0](
            {"status": "finished", "filename": str(media), "info_dict": {}}
        )

    install_fake(monkeypatch, behavior)
    request = make_request(
        tmp_path,
        quality=QualityPreset.CUSTOM,
        custom_format="137+140",
    )
    YtDlpDownloader().download(request, lambda update: None, lambda: False)
    assert FakeYoutubeDL.last_options["format"] == "137+140"


def test_media_and_archive_options_can_be_disabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    media = tmp_path / "Custom [abc].mp4"

    def behavior(fake: FakeYoutubeDL) -> None:
        media.write_bytes(b"custom")
        fake.options["progress_hooks"][0](
            {"status": "finished", "filename": str(media), "info_dict": {}}
        )

    install_fake(monkeypatch, behavior)
    request = make_request(
        tmp_path,
        options=DownloadOptions(
            skip_existing=False,
            write_thumbnail=True,
        ),
    )
    YtDlpDownloader().download(request, lambda update: None, lambda: False)
    assert "download_archive" not in FakeYoutubeDL.last_options
    assert FakeYoutubeDL.last_options["writethumbnail"] is True


def test_cancellation_is_checked_in_hooks(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def behavior(fake: FakeYoutubeDL) -> None:
        fake.options["progress_hooks"][0](
            {"status": "downloading", "downloaded_bytes": 1, "total_bytes": 2}
        )

    install_fake(monkeypatch, behavior)
    with pytest.raises(DownloadCancelled):
        YtDlpDownloader().download(make_request(tmp_path), lambda update: None, lambda: True)


def test_intermediate_files_removed_by_postprocessing_are_dropped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    intermediate = tmp_path / "Video.webm"
    final = tmp_path / "Video.m4a"

    def behavior(fake: FakeYoutubeDL) -> None:
        intermediate.write_bytes(b"webm")
        final.write_bytes(b"m4a")
        fake.options["progress_hooks"][0](
            {"status": "finished", "filename": str(intermediate), "info_dict": {}}
        )
        fake.options["postprocessor_hooks"][0](
            {"status": "finished", "info_dict": {"filepath": str(final)}}
        )
        intermediate.unlink()

    install_fake(monkeypatch, behavior)
    result = YtDlpDownloader().download(
        make_request(tmp_path, quality=QualityPreset.AUDIO),
        lambda update: None,
        lambda: False,
    )
    assert result.paths == (final,)


def test_no_downloaded_file_is_an_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    install_fake(monkeypatch, lambda fake: None)
    with pytest.raises(DownloadFailed):
        YtDlpDownloader().download(make_request(tmp_path), lambda update: None, lambda: False)


def test_non_media_hook_paths_are_ignored(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    media = tmp_path / "Video.mp4"
    thumbnail = tmp_path / "Video.jpg"
    part = tmp_path / "Video.mp4.part"

    def behavior(fake: FakeYoutubeDL) -> None:
        for path in (media, thumbnail, part):
            path.write_bytes(b"x")
        hook = fake.options["progress_hooks"][0]
        hook({"status": "finished", "filename": str(thumbnail), "info_dict": {}})
        hook({"status": "finished", "filename": str(part), "info_dict": {}})
        hook({"status": "finished", "filename": str(media), "info_dict": {}})

    install_fake(monkeypatch, behavior)
    result = YtDlpDownloader().download(make_request(tmp_path), lambda update: None, lambda: False)
    assert result.paths == (media,)


def test_download_error_is_mapped_to_download_failed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def behavior(fake: FakeYoutubeDL) -> None:
        raise ConnectionError("connection reset by peer")

    install_fake(monkeypatch, behavior)
    with pytest.raises(DownloadFailed):
        YtDlpDownloader().download(make_request(tmp_path), lambda update: None, lambda: False)


def test_format_error_is_mapped_to_format_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def behavior(fake: FakeYoutubeDL) -> None:
        raise RuntimeError(
            "ERROR: [twitter] 123: Requested format is not available. "
            "Use --list-formats for a list of available formats"
        )

    install_fake(monkeypatch, behavior)
    with pytest.raises(FormatUnavailable) as excinfo:
        YtDlpDownloader().download(make_request(tmp_path), lambda update: None, lambda: False)
    assert "matching quality" in excinfo.value.message
    assert excinfo.value.hint


def test_disk_full_error_is_mapped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def behavior(fake: FakeYoutubeDL) -> None:
        raise OSError("No space left on device")

    install_fake(monkeypatch, behavior)
    with pytest.raises(DiskFull):
        YtDlpDownloader().download(make_request(tmp_path), lambda update: None, lambda: False)


def test_map_error_uses_requested_fallback() -> None:
    assert isinstance(map_ytdlp_error(RuntimeError("odd")), ResolveFailed)
    assert isinstance(
        map_ytdlp_error(RuntimeError("odd"), fallback=DownloadFailed),
        DownloadFailed,
    )
