from __future__ import annotations

from pathlib import Path

from flask import Flask

from stow import __version__
from stow.config import Config
from stow.domain.enums import JobKind, QualityPreset
from stow.domain.models import FileRecord, Job, new_id, utcnow
from stow.infra.fake_downloader import FakeDownloader
from stow.infra.repositories import SqliteFileRepository
from stow.web.app import create_app


def make_job(title: str = "A video") -> Job:
    return Job(
        id=new_id(),
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        kind=JobKind.VIDEO,
        quality=QualityPreset.BEST,
        title=title,
    )


def make_file(
    job: Job, relative_path: str, *, size: int = 5, mime: str = "video/mp4"
) -> FileRecord:
    return FileRecord(
        id=new_id(),
        job_id=job.id,
        title="A video",
        filename=relative_path.rsplit("/", 1)[-1],
        relative_path=relative_path,
        size=size,
        mime=mime,
        created_at=utcnow(),
    )


def test_page_renders(client) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.content_type.startswith("text/html")
    body = response.get_data(as_text=True)
    assert "Paste a link." in body
    assert "Keep the file." in body
    assert "/static/css/app.css" in body
    assert "/static/js/app.js" in body


def test_settings(client, app) -> None:
    response = client.get("/api/settings")
    assert response.status_code == 200
    data = response.get_json()
    assert data["version"] == __version__
    assert data["ytdlp"] == "fake-2026.01.01"
    assert data["ffmpeg"] is True
    assert data["worker"] is False
    assert data["max_jobs"] == 1
    assert data["allow_any_url"] is False
    assert data["downloads_dir"] == str(app.extensions["stow_file_store"].root)
    assert data["disk"]["free_bytes"] > 0
    assert data["disk"]["total_bytes"] >= data["disk"]["free_bytes"]


def test_library_empty(client) -> None:
    response = client.get("/api/library")
    assert response.status_code == 200
    data = response.get_json()
    assert data["files"] == []
    assert data["total_size"] == 0
    assert data["free_space"] > 0


def test_library_lists_existing_files_and_serves_them(
    client, app, file_store, file_repository: SqliteFileRepository
) -> None:
    job = make_job()
    app.extensions["stow_job_repository"].add(job)
    path = file_store.root / "Folder" / "Video [abc].mp4"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"video-bytes")
    record = file_store.register(job, [path])[0]
    file_repository.add(record)

    response = client.get("/api/library")
    data = response.get_json()
    assert len(data["files"]) == 1
    entry = data["files"][0]
    assert entry["id"] == record.id
    assert entry["relative_path"] == "Folder/Video [abc].mp4"
    assert entry["size"] == len(b"video-bytes")
    assert entry["download_url"] == f"/api/library/{record.id}/file"
    assert data["total_size"] == len(b"video-bytes")

    download = client.get(entry["download_url"])
    assert download.status_code == 200
    assert download.data == b"video-bytes"
    assert download.content_type.startswith("video/mp4")
    assert "attachment" in download.headers["Content-Disposition"]
    assert "Video" in download.headers["Content-Disposition"]
    download.close()

    deleted = client.delete(f"/api/library/{record.id}")
    assert deleted.status_code == 204
    assert not path.exists()
    assert file_repository.get(record.id) is None
    assert client.get(entry["download_url"]).status_code == 404


def test_library_sends_unicode_filenames_safely(
    client, app, file_store, file_repository: SqliteFileRepository
) -> None:
    job = make_job()
    app.extensions["stow_job_repository"].add(job)
    path = file_store.root / "Video ünïcode [abc].mp4"
    path.write_bytes(b"unicode")
    record = file_store.register(job, [path])[0]
    file_repository.add(record)

    response = client.get(f"/api/library/{record.id}/file")
    assert response.status_code == 200
    disposition = response.headers["Content-Disposition"]
    assert "filename*" in disposition.lower()
    assert response.data == b"unicode"
    response.close()


def test_library_skips_missing_files(
    client, app, file_store, file_repository: SqliteFileRepository
) -> None:
    job = make_job()
    app.extensions["stow_job_repository"].add(job)
    record = make_file(job, "gone.mp4")
    file_repository.add(record)

    response = client.get("/api/library")
    assert response.json["files"] == []


def test_library_rejects_unsafe_paths(client, app, file_repository: SqliteFileRepository) -> None:
    job = make_job()
    app.extensions["stow_job_repository"].add(job)
    record = make_file(job, "../escape.mp4")
    file_repository.add(record)

    assert client.get("/api/library").json["files"] == []
    response = client.get(f"/api/library/{record.id}/file")
    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_path"
    assert client.delete(f"/api/library/{record.id}").status_code == 400


def test_library_unknown_file(client) -> None:
    response = client.get("/api/library/nope/file")
    assert response.status_code == 404
    assert response.json["error"]["code"] == "not_found"
    assert client.delete("/api/library/nope").status_code == 404


def test_settings_and_library_require_token(tmp_path: Path) -> None:
    config = Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        token="secret",
        log_level="WARNING",
    )
    app: Flask = create_app(config=config, downloader=FakeDownloader())
    app.config.update(TESTING=True)
    client = app.test_client()

    assert client.get("/api/settings").status_code == 401
    assert client.get("/api/library").status_code == 401
    assert client.get("/api/settings", headers={"X-Stow-Token": "secret"}).status_code == 200
    assert client.get("/api/library", headers={"X-Stow-Token": "secret"}).status_code == 200


def test_job_title_round_trip(client) -> None:
    response = client.post(
        "/api/jobs",
        json={
            "url": "https://youtu.be/dQw4w9WgXcQ",
            "kind": "video",
            "quality": "best",
            "title": "  A nice title  ",
        },
    )
    assert response.status_code == 202
    job = response.get_json()["job"]
    assert job["title"] == "A nice title"
    assert client.get(f"/api/jobs/{job['id']}").json["job"]["title"] == "A nice title"
