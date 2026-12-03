from __future__ import annotations

from pathlib import Path

import pytest

from stow.domain.errors import InvalidPath
from stow.domain.models import FileRecord, Job, JobKind, QualityPreset, utcnow
from stow.infra.file_store import LocalFileStore


def make_job() -> Job:
    return Job(
        id="job1",
        url="https://www.youtube.com/watch?v=abc",
        kind=JobKind.VIDEO,
        quality=QualityPreset.BEST,
    )


@pytest.mark.parametrize(
    "relative",
    [
        "",
        "../escape.mp4",
        "Folder/../../escape.mp4",
        "/etc/passwd",
        "\\windows\\system32\\x",
        "C:\\Windows\\x.mp4",
        "bad\x00name.mp4",
    ],
)
def test_unsafe_paths_are_rejected(file_store: LocalFileStore, relative: str) -> None:
    with pytest.raises(InvalidPath):
        file_store.safe_path(relative)


def test_safe_path_accepts_nested_relative_path(file_store: LocalFileStore) -> None:
    path = file_store.safe_path("Playlist/01 - Video.mp4")
    assert path == file_store.root / "Playlist" / "01 - Video.mp4"


def test_long_unicode_paths_are_supported(file_store: LocalFileStore) -> None:
    relative = f"Long playlist {'a' * 80}/{'b' * 100} - Video ünïcode {'c' * 80}.mp4"
    path = file_store.safe_path(relative)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"x")
    record = file_store.register(make_job(), [path])[0]
    assert record.relative_path == relative
    assert record.filename.startswith("b" * 100)
    assert record.title.endswith("c" * 80)


def test_symlink_escape_is_rejected(file_store: LocalFileStore, tmp_path: Path) -> None:
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(b"x")
    link = file_store.root / "link.mp4"
    link.symlink_to(outside)
    with pytest.raises(InvalidPath):
        file_store.safe_path("link.mp4")
    with pytest.raises(InvalidPath):
        file_store.relative_path(link)


def test_relative_path_rejects_outside_file(file_store: LocalFileStore, tmp_path: Path) -> None:
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(b"x")
    with pytest.raises(InvalidPath):
        file_store.relative_path(outside)


def test_register_existing_files(file_store: LocalFileStore) -> None:
    video = file_store.root / "Folder" / "Video [abc].mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"video")
    notes = file_store.root / "notes.txt"
    notes.write_text("hello", encoding="utf-8")
    missing = file_store.root / "missing.mp4"

    records = file_store.register(make_job(), [video, notes, missing])
    assert [record.relative_path for record in records] == [
        "Folder/Video [abc].mp4",
        "notes.txt",
    ]
    assert records[0].filename == "Video [abc].mp4"
    assert records[0].title == "Video [abc]"
    assert records[0].size == 5
    assert records[0].mime == "video/mp4"
    assert records[0].job_id == "job1"
    assert records[1].mime == "text/plain"


def test_delete_removes_file_and_empty_folder(file_store: LocalFileStore) -> None:
    video = file_store.root / "Folder" / "Video.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"video")
    record = file_store.register(make_job(), [video])[0]

    file_store.delete(record)
    assert not video.exists()
    assert not (file_store.root / "Folder").exists()


def test_delete_keeps_folder_with_other_files(file_store: LocalFileStore) -> None:
    folder = file_store.root / "Folder"
    folder.mkdir()
    first = folder / "One.mp4"
    second = folder / "Two.mp4"
    first.write_bytes(b"1")
    second.write_bytes(b"2")
    record = file_store.register(make_job(), [first])[0]

    file_store.delete(record)
    assert not first.exists()
    assert second.exists()


def test_delete_missing_file_is_quiet(file_store: LocalFileStore) -> None:
    record = FileRecord(
        id="f1",
        job_id="job1",
        title="Missing",
        filename="missing.mp4",
        relative_path="missing.mp4",
        size=1,
        mime="video/mp4",
        created_at=utcnow(),
    )
    file_store.delete(record)


def test_free_space_is_positive(file_store: LocalFileStore) -> None:
    assert file_store.free_space() > 0
