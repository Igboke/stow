from __future__ import annotations

from pathlib import Path

from flask import Flask

from stow.config import Config
from stow.infra.fake_downloader import FakeDownloader
from stow.web.app import create_app

VIDEO_URL = "https://youtu.be/dQw4w9WgXcQ"
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLabcdefghijklmnopqrstuvwxyz012345"


def create_job(client, **overrides: object):
    payload: dict[str, object] = {
        "url": VIDEO_URL,
        "kind": "video",
        "quality": "1080",
    }
    payload.update(overrides)
    return client.post("/api/jobs", json=payload)


def test_create_video_job(client) -> None:
    response = create_job(client)
    assert response.status_code == 202
    job = response.get_json()["job"]
    assert job["url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert job["kind"] == "video"
    assert job["quality"] == "1080"
    assert job["status"] == "queued"
    assert job["progress"] == 0.0
    assert job["error"] is None
    assert job["cancel_requested"] is False
    assert job["created_at"].endswith("Z")
    assert job["started_at"] is None


def test_create_playlist_job_with_subset_and_options(client) -> None:
    response = create_job(
        client,
        url=PLAYLIST_URL,
        kind="playlist",
        quality="audio",
        playlist_items="1, 3, 5-7",
        options={
            "skip_existing": False,
            "write_thumbnail": True,
            "embed_metadata": True,
        },
    )
    assert response.status_code == 202
    job = response.get_json()["job"]
    assert job["kind"] == "playlist"
    assert job["playlist_items"] == "1,3,5-7"
    assert job["quality"] == "audio"


def test_create_requires_a_json_object(client) -> None:
    response = client.post("/api/jobs", data="{not json", content_type="application/json")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad_request"


def test_create_rejects_extra_top_level_fields(client) -> None:
    response = create_job(client, filename="owned.mp4")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad_request"


def test_create_rejects_extra_option_fields(client) -> None:
    response = create_job(client, options={"skip_existing": True, "evil": 1})
    assert response.status_code == 400


def test_create_rejects_bad_kind_and_quality(client) -> None:
    assert create_job(client, kind="channel").status_code == 400
    assert create_job(client, kind="playlist").status_code == 400
    assert create_job(client, quality="4k").status_code == 400


def test_create_rejects_items_for_video(client) -> None:
    response = create_job(client, playlist_items="1,2")
    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "invalid_playlist_items"


def test_create_rejects_custom_without_selector(client) -> None:
    response = create_job(client, quality="custom")
    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "invalid_quality"


def test_create_rejects_bad_custom_selector(client) -> None:
    response = create_job(client, quality="custom", custom_format="--exec rm")
    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "invalid_quality"


def test_create_rejects_when_disk_is_low(client, app, monkeypatch) -> None:
    monkeypatch.setattr(app.extensions["stow_file_store"], "free_space", lambda: 0)
    response = create_job(client)
    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "disk_full"


def test_create_requires_worker_enabled(tmp_path: Path) -> None:
    config = Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        worker_enabled=False,
        log_level="WARNING",
    )
    app: Flask = create_app(config=config, downloader=FakeDownloader())
    app.config.update(TESTING=True)
    response = app.test_client().post(
        "/api/jobs",
        json={"url": VIDEO_URL, "kind": "video", "quality": "best"},
    )
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "worker_unavailable"


def test_create_generic_job_when_enabled(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("stow.domain.urls._resolve_host", lambda _host: ("93.184.216.34",))
    config = Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        allow_any_url=True,
        log_level="WARNING",
    )
    app: Flask = create_app(config=config, downloader=FakeDownloader())
    app.config.update(TESTING=True)
    response = create_job(app.test_client(), url="https://vimeo.com/12345")
    assert response.status_code == 202
    assert response.get_json()["job"]["url"] == "https://vimeo.com/12345"


def test_list_jobs_and_counts(client) -> None:
    first = create_job(client).get_json()["job"]
    second = create_job(client, url=PLAYLIST_URL, kind="playlist").get_json()["job"]

    response = client.get("/api/jobs")
    assert response.status_code == 200
    data = response.get_json()
    assert {job["id"] for job in data["jobs"]} == {first["id"], second["id"]}
    assert data["active"] == 2
    assert data["queued"] == 2

    assert len(client.get("/api/jobs?limit=1").get_json()["jobs"]) == 1
    filtered = client.get("/api/jobs?status=queued").get_json()
    assert len(filtered["jobs"]) == 2
    assert client.get("/api/jobs?status=active").get_json()["active"] == 2
    assert client.get("/api/jobs?status=failed").get_json()["jobs"] == []


def test_list_rejects_bad_query(client) -> None:
    assert client.get("/api/jobs?limit=0").status_code == 400
    assert client.get("/api/jobs?limit=500").status_code == 400
    assert client.get("/api/jobs?status=wat").status_code == 400


def test_get_job(client) -> None:
    job = create_job(client).get_json()["job"]
    response = client.get(f"/api/jobs/{job['id']}")
    assert response.status_code == 200
    assert response.get_json()["job"]["id"] == job["id"]


def test_get_unknown_job(client) -> None:
    response = client.get("/api/jobs/nope")
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


def test_cancel_queued_job(client) -> None:
    job = create_job(client).get_json()["job"]
    response = client.post(f"/api/jobs/{job['id']}/cancel")
    assert response.status_code == 202
    assert response.get_json()["job"]["status"] == "cancelled"
    again = client.post(f"/api/jobs/{job['id']}/cancel")
    assert again.status_code == 409
    assert again.get_json()["error"]["code"] == "conflict"


def test_retry_cancelled_job(client) -> None:
    job = create_job(client).get_json()["job"]
    client.post(f"/api/jobs/{job['id']}/cancel")
    response = client.post(f"/api/jobs/{job['id']}/retry")
    assert response.status_code == 202
    retried = response.get_json()["job"]
    assert retried["id"] == job["id"]
    assert retried["status"] == "queued"
    assert retried["progress"] == 0.0
    assert retried["error"] is None


def test_retry_completed_job_is_rejected(client, app) -> None:
    from stow.domain.enums import JobStatus

    job = create_job(client).get_json()["job"]
    repository = app.extensions["stow_job_repository"]
    stored = repository.get(job["id"])
    stored.transition_to(JobStatus.RUNNING)
    stored.transition_to(JobStatus.COMPLETED)
    repository.update(stored)
    response = client.post(f"/api/jobs/{job['id']}/retry")
    assert response.status_code == 409


def test_delete_terminal_job(client) -> None:
    job = create_job(client).get_json()["job"]
    client.post(f"/api/jobs/{job['id']}/cancel")
    response = client.delete(f"/api/jobs/{job['id']}")
    assert response.status_code == 204
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404


def test_delete_active_job_is_rejected(client) -> None:
    job = create_job(client).get_json()["job"]
    response = client.delete(f"/api/jobs/{job['id']}")
    assert response.status_code == 409


def test_jobs_require_token_when_configured(tmp_path: Path) -> None:
    config = Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        token="secret",
        log_level="WARNING",
    )
    app: Flask = create_app(config=config, downloader=FakeDownloader())
    app.config.update(TESTING=True)
    client = app.test_client()
    assert client.get("/api/jobs").status_code == 401
    assert client.get("/api/jobs", headers={"X-Stow-Token": "secret"}).status_code == 200
