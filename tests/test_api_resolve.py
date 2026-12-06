from __future__ import annotations

from pathlib import Path

from flask import Flask

from stow import __version__
from stow.config import Config
from stow.infra.fake_downloader import FakeDownloader
from stow.web.app import create_app

VIDEO_URL = "https://youtu.be/dQw4w9WgXcQ"
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLabcdefghijklmnopqrstuvwxyz012345"
AMBIGUOUS_URL = (
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabcdefghijklmnopqrstuvwxyz012345"
)


def test_health(client) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.content_type == "application/json"
    data = response.get_json()
    assert data["status"] == "ok"
    assert data["app"] == "stow"
    assert data["version"] == __version__
    assert data["ytdlp"] == "fake-2026.01.01"
    assert data["ffmpeg"] is True
    assert data["worker"] is False


def test_resolve_video(client) -> None:
    response = client.post("/api/resolve", json={"url": VIDEO_URL})
    assert response.status_code == 200
    data = response.get_json()
    assert data["kind"] == "video"
    assert data["id"] == "dQw4w9WgXcQ"
    assert data["title"] == "A sample video"
    assert data["channel"] == "Sample channel"
    assert data["duration"] == 724
    assert data["available_modes"] == ["video"]
    assert data["is_live"] is False
    assert data["age_limit"] == 0
    assert [preset["id"] for preset in data["presets"]] == [
        "best",
        "1080",
        "720",
        "480",
        "audio",
        "custom",
    ]
    assert len(data["formats"]) == 4
    assert data["formats"][0]["resolution"] == "1920x1080"


def test_resolve_playlist(client) -> None:
    response = client.post("/api/resolve", json={"url": PLAYLIST_URL})
    assert response.status_code == 200
    data = response.get_json()
    assert data["kind"] == "playlist"
    assert data["count"] == 5
    assert data["duration"] == 1054
    assert data["available_modes"] == ["playlist"]
    assert data["truncated"] is False
    assert len(data["entries"]) == 5
    assert data["entries"][0] == {
        "index": 1,
        "id": "sample00001",
        "title": "Sample video 1",
        "duration": 724,
        "thumbnail": None,
        "url": "https://www.youtube.com/watch?v=sample00001",
    }


def test_resolve_ambiguous_defaults_to_video(client) -> None:
    response = client.post("/api/resolve", json={"url": AMBIGUOUS_URL})
    data = response.get_json()
    assert response.status_code == 200
    assert data["kind"] == "video"
    assert data["available_modes"] == ["video", "playlist"]


def test_resolve_ambiguous_playlist_mode(client) -> None:
    response = client.post("/api/resolve", json={"url": AMBIGUOUS_URL, "mode": "playlist"})
    data = response.get_json()
    assert response.status_code == 200
    assert data["kind"] == "playlist"
    assert data["available_modes"] == ["video", "playlist"]


def test_resolve_rejects_unsupported_host(client) -> None:
    response = client.post("/api/resolve", json={"url": "https://example.com/video"})
    assert response.status_code == 400
    data = response.get_json()
    assert data["error"]["code"] == "invalid_url"
    assert "YouTube" in data["error"]["message"]


def test_resolve_rejects_video_mode_on_playlist(client) -> None:
    response = client.post("/api/resolve", json={"url": PLAYLIST_URL, "mode": "video"})
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_url"


def test_resolve_rejects_extra_fields(client) -> None:
    response = client.post("/api/resolve", json={"url": VIDEO_URL, "quality": "1080"})
    assert response.status_code == 400
    data = response.get_json()
    assert data["error"]["code"] == "bad_request"
    assert "hint" in data["error"]


def test_resolve_rejects_missing_url(client) -> None:
    response = client.post("/api/resolve", json={})
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad_request"


def test_resolve_rejects_invalid_mode(client) -> None:
    response = client.post("/api/resolve", json={"url": VIDEO_URL, "mode": "audio"})
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad_request"


def test_resolve_rejects_non_object_body(client) -> None:
    response = client.post("/api/resolve", json=[VIDEO_URL])
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad_request"


def test_resolve_rejects_malformed_json(client) -> None:
    response = client.post("/api/resolve", data="{not json", content_type="application/json")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad_request"


def test_resolve_rejects_oversized_body(client) -> None:
    response = client.post(
        "/api/resolve",
        data="x" * (70 * 1024),
        content_type="application/json",
    )
    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "payload_too_large"


def test_resolve_maps_bot_check(client) -> None:
    response = client.post("/api/resolve", json={"url": "https://youtu.be/bot"})
    assert response.status_code == 422
    data = response.get_json()
    assert data["error"]["code"] == "bot_check"
    assert data["error"]["message"] == ("YouTube asked for a sign-in check. Try again in a moment.")


def test_resolve_maps_download_failure(client) -> None:
    response = client.post("/api/resolve", json={"url": "https://youtu.be/fail"})
    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "download_failed"


def any_url_client(tmp_path: Path, monkeypatch) -> Flask:
    monkeypatch.setattr("stow.domain.urls._resolve_host", lambda _host: ("93.184.216.34",))
    config = Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        allow_any_url=True,
        log_level="WARNING",
    )
    app: Flask = create_app(config=config, downloader=FakeDownloader())
    app.config.update(TESTING=True)
    return app


def test_resolve_generic_video_when_enabled(tmp_path: Path, monkeypatch) -> None:
    app = any_url_client(tmp_path, monkeypatch)
    response = app.test_client().post("/api/resolve", json={"url": "https://vimeo.com/12345"})
    assert response.status_code == 200
    data = response.get_json()
    assert data["kind"] == "video"
    assert data["webpage_url"] == "https://vimeo.com/12345"
    assert data["available_modes"] == ["video"]


def test_resolve_generic_playlist_when_enabled(tmp_path: Path, monkeypatch) -> None:
    app = any_url_client(tmp_path, monkeypatch)
    response = app.test_client().post(
        "/api/resolve",
        json={"url": "https://vimeo.com/playlist/12345"},
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data["kind"] == "playlist"
    assert data["available_modes"] == ["playlist"]


def test_settings_exposes_any_url_flag(tmp_path: Path, monkeypatch) -> None:
    app = any_url_client(tmp_path, monkeypatch)
    data = app.test_client().get("/api/settings").get_json()
    assert data["allow_any_url"] is True


def test_unknown_api_route_returns_json(client) -> None:
    response = client.get("/api/nope")
    assert response.status_code == 404
    assert response.content_type == "application/json"
    assert response.get_json()["error"]["code"] == "not_found"


def test_unknown_page_route_returns_html(client) -> None:
    response = client.get("/nope")
    assert response.status_code == 404
    assert response.content_type.startswith("text/html")


def test_unexpected_api_error_returns_json(tmp_path: Path) -> None:
    config = Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        log_level="WARNING",
    )
    app = create_app(config=config, downloader=FakeDownloader())
    app.config.update(TESTING=False)

    @app.get("/api/boom")
    def boom() -> str:
        raise RuntimeError("boom")

    response = app.test_client().get("/api/boom")
    assert response.status_code == 500
    assert response.get_json()["error"]["code"] == "internal_error"
    assert "boom" not in response.get_data(as_text=True)


def test_unexpected_page_error_returns_plain_text(tmp_path: Path) -> None:
    config = Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        log_level="WARNING",
    )
    app = create_app(config=config, downloader=FakeDownloader())
    app.config.update(TESTING=False)

    @app.get("/boom")
    def boom() -> str:
        raise RuntimeError("boom")

    response = app.test_client().get("/boom")
    assert response.status_code == 500
    assert response.content_type.startswith("text/plain")


def test_wrong_method_returns_json(client) -> None:
    response = client.post("/api/health", json={})
    assert response.status_code == 405
    assert response.get_json()["error"]["code"] == "bad_request"


def test_no_cors_headers(client) -> None:
    response = client.get("/api/health")
    assert "Access-Control-Allow-Origin" not in response.headers


def test_security_headers(client) -> None:
    response = client.get("/")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def _token_app(tmp_path: Path) -> Flask:
    config = Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        token="secret-token",
        log_level="WARNING",
    )
    app = create_app(config=config, downloader=FakeDownloader())
    app.config.update(TESTING=True)
    return app


def test_health_stays_public_with_token(tmp_path: Path) -> None:
    client = _token_app(tmp_path).test_client()
    assert client.get("/api/health").status_code == 200


def test_token_required_for_resolve(tmp_path: Path) -> None:
    client = _token_app(tmp_path).test_client()
    response = client.post("/api/resolve", json={"url": VIDEO_URL})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "unauthorized"


def test_token_accepted_in_header(tmp_path: Path) -> None:
    client = _token_app(tmp_path).test_client()
    response = client.post(
        "/api/resolve",
        json={"url": VIDEO_URL},
        headers={"X-Stow-Token": "secret-token"},
    )
    assert response.status_code == 200


def test_token_accepted_in_query(tmp_path: Path) -> None:
    client = _token_app(tmp_path).test_client()
    response = client.post("/api/resolve?token=secret-token", json={"url": VIDEO_URL})
    assert response.status_code == 200


def test_wrong_token_rejected(tmp_path: Path) -> None:
    client = _token_app(tmp_path).test_client()
    response = client.post(
        "/api/resolve",
        json={"url": VIDEO_URL},
        headers={"X-Stow-Token": "wrong"},
    )
    assert response.status_code == 401
