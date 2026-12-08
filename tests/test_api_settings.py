from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from flask import Flask

from stow.config import Config
from stow.desktop_settings import DesktopSettings, DesktopSettingsStore
from stow.domain.errors import BadRequest
from stow.infra.fake_downloader import FakeDownloader
from stow.services.settings import MAX_COOKIE_BYTES, validate_netscape_cookies
from stow.web.app import create_app

COOKIE_TEXT = (
    "# Netscape HTTP Cookie File\n"
    ".x.com\tTRUE\t/\tTRUE\t1893456000\tauth_token\tsecret-cookie-value\n"
)
VIMEO_URL = "https://vimeo.com/12345"


def make_config(tmp_path: Path, **overrides: object) -> Config:
    values: dict[str, object] = {
        "data_dir": tmp_path / "data",
        "download_dir": tmp_path / "downloads",
        "log_level": "WARNING",
    }
    values.update(overrides)
    return Config(**values)  # type: ignore[arg-type]


def make_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **overrides: object) -> Flask:
    monkeypatch.setattr("stow.domain.urls._resolve_host", lambda _host: ("93.184.216.34",))
    app = create_app(config=make_config(tmp_path, **overrides), downloader=FakeDownloader())
    app.config.update(TESTING=True)
    return app


def upload(client, raw: bytes = COOKIE_TEXT.encode("utf-8"), name: str = "cookies.txt", **kwargs):
    return client.post(
        "/api/settings/cookies",
        data={"file": (io.BytesIO(raw), name)},
        content_type="multipart/form-data",
        **kwargs,
    )


def test_patch_toggles_any_url_at_runtime_and_persists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = make_app(tmp_path, monkeypatch)
    client = app.test_client()

    assert client.get("/api/settings").get_json()["allow_any_url"] is False
    assert client.post("/api/resolve", json={"url": VIMEO_URL}).status_code == 400

    response = client.patch("/api/settings", json={"allow_any_url": True})
    assert response.status_code == 200
    data = response.get_json()
    assert data["allow_any_url"] is True
    assert data["local"] is True

    assert client.post("/api/resolve", json={"url": VIMEO_URL}).status_code == 200
    job = client.post(
        "/api/jobs",
        json={"url": VIMEO_URL, "kind": "video", "quality": "best"},
    )
    assert job.status_code == 202

    stored = json.loads((tmp_path / "data" / "desktop.json").read_text(encoding="utf-8"))
    assert stored["allow_any_url"] is True

    restarted = make_app(tmp_path, monkeypatch)
    assert restarted.test_client().get("/api/settings").get_json()["allow_any_url"] is True


def test_saved_choice_overrides_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = DesktopSettingsStore(tmp_path / "data" / "desktop.json")
    store.save(DesktopSettings(allow_any_url=False))

    app = make_app(tmp_path, monkeypatch, allow_any_url=True)
    assert app.test_client().get("/api/settings").get_json()["allow_any_url"] is False


def test_patch_rejects_unknown_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_app(tmp_path, monkeypatch).test_client()
    response = client.patch("/api/settings", json={"allow_any_url": True, "evil": 1})
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad_request"


def test_settings_mutations_are_local_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_app(tmp_path, monkeypatch).test_client()
    remote = {"REMOTE_ADDR": "192.168.1.22"}

    for response in (
        client.patch("/api/settings", json={"allow_any_url": True}, environ_base=remote),
        upload(client, environ_base=remote),
        client.delete("/api/settings/cookies", environ_base=remote),
    ):
        assert response.status_code == 403
        assert response.get_json()["error"]["code"] == "local_only"


def test_cookie_import_reports_status_without_contents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    app = make_app(tmp_path, monkeypatch)
    client = app.test_client()

    before = client.get("/api/settings").get_json()["cookies"]
    assert before == {"configured": False, "updated_at": None, "managed": True}

    response = upload(client)
    assert response.status_code == 201
    cookies = response.get_json()["cookies"]
    assert cookies["configured"] is True
    assert cookies["updated_at"].endswith("Z")
    assert "secret-cookie-value" not in response.get_data(as_text=True)

    target = tmp_path / "data" / "cookies.txt"
    assert target.read_text(encoding="utf-8") == COOKIE_TEXT
    if target.stat().st_mode & 0o777 != 0o600:
        pytest.fail("Imported cookies must be private")
    assert "secret-cookie-value" not in caplog.text

    status = client.get("/api/settings").get_json()["cookies"]
    assert status["configured"] is True
    assert status["updated_at"] == cookies["updated_at"]


def test_cookie_import_rejects_bad_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_app(tmp_path, monkeypatch).test_client()
    target = tmp_path / "data" / "cookies.txt"

    assert upload(client, b"not a cookie file").status_code == 400
    assert upload(client, b"# Netscape HTTP Cookie File\n").status_code == 400
    assert upload(client, b".x.com\tTRUE\t/\tTRUE\t1893456000\tauth_token\n").status_code == 400
    assert not target.exists()


def test_validate_netscape_cookies_rejects_oversized_input() -> None:
    with pytest.raises(BadRequest) as caught:
        validate_netscape_cookies(b"# Netscape HTTP Cookie File\n" + b"x" * MAX_COOKIE_BYTES)
    assert caught.value.code == "bad_request"


def test_cookie_remove_is_idempotent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_app(tmp_path, monkeypatch).test_client()
    assert upload(client).status_code == 201
    target = tmp_path / "data" / "cookies.txt"
    assert target.is_file()

    assert client.delete("/api/settings/cookies").status_code == 204
    assert not target.exists()
    assert client.get("/api/settings").get_json()["cookies"]["configured"] is False
    assert client.delete("/api/settings/cookies").status_code == 204


def test_explicit_cookie_file_is_not_managed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    explicit = tmp_path / "my-export.txt"
    explicit.write_text(COOKIE_TEXT, encoding="utf-8")

    client = make_app(tmp_path, monkeypatch, cookies_file=explicit).test_client()
    cookies = client.get("/api/settings").get_json()["cookies"]
    assert cookies["configured"] is True
    assert cookies["managed"] is False

    assert upload(client).status_code == 409
    assert client.delete("/api/settings/cookies").status_code == 409
    assert explicit.read_text(encoding="utf-8") == COOKIE_TEXT
    assert not (tmp_path / "data" / "cookies.txt").exists()


def test_cookie_upload_requires_a_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_app(tmp_path, monkeypatch).test_client()
    response = client.post("/api/settings/cookies", data={}, content_type="multipart/form-data")
    assert response.status_code == 400


def test_validate_netscape_cookies_accepts_httponly_prefix() -> None:
    raw = (
        b"# Netscape HTTP Cookie File\n"
        b"#HttpOnly_.x.com\tTRUE\t/\tTRUE\t1893456000\tauth_token\tvalue\n"
    )
    assert validate_netscape_cookies(raw) == 1
