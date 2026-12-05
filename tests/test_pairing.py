from __future__ import annotations

import ipaddress
from dataclasses import replace
from pathlib import Path
from urllib.parse import unquote

import pytest
from flask import Flask

from stow.config import Config
from stow.infra.fake_downloader import FakeDownloader
from stow.web.app import create_app
from stow.web.pairing import (
    COOKIE_NAME,
    PairingManager,
    detect_lan_addresses,
    pair_url,
    pairing_candidates,
    qr_data_uri,
)

LAN_IP = "192.168.1.50"


class Clock:
    def __init__(self, now: float = 1_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeController:
    """Stands in for the desktop supervisor inside route tests."""

    def __init__(self, app: Flask) -> None:
        self.app = app
        self.last_error: str | None = None
        self.token = "pair-token-with-enough-entropy"
        self.enable_calls = 0
        self.disable_calls = 0

    def _swap(self, **changes: object) -> Config:
        config = replace(self.app.extensions["stow_config"], **changes)  # type: ignore[arg-type]
        self.app.extensions["stow_config"] = config
        return config

    def enable(self) -> Config:
        self.enable_calls += 1
        return self._swap(host="0.0.0.0", token=self.token)

    def disable(self) -> Config:
        self.disable_calls += 1
        return self._swap(host="127.0.0.1", token=None)


def build_app(tmp_path: Path, **overrides: object) -> Flask:
    values: dict[str, object] = {
        "data_dir": tmp_path / "data",
        "download_dir": tmp_path / "downloads",
        "log_level": "WARNING",
    }
    values.update(overrides)
    config = Config(**values)  # type: ignore[arg-type]
    app = create_app(config=config, downloader=FakeDownloader())
    app.config.update(TESTING=True)
    return app


@pytest.fixture
def lan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("stow.web.pairing.detect_lan_addresses", lambda: [LAN_IP])


def test_pairing_manager_reuses_and_expires_codes() -> None:
    clock = Clock()
    manager = PairingManager(ttl_seconds=60, clock=clock, code_factory=lambda: "code")
    first = manager.current()
    assert manager.current() == first
    assert manager.remaining() == 60

    clock.now += 61
    second = manager.current()
    assert second.value == "code"
    assert second.expires_at > first.expires_at


def test_pairing_manager_rotates_and_consumes_codes() -> None:
    values = iter(["first", "second", "third"])
    manager = PairingManager(ttl_seconds=60, clock=Clock(), code_factory=lambda: next(values))
    first = manager.current()
    assert manager.redeem("wrong") is False
    assert manager.redeem(first.value) is True
    assert manager.redeem(first.value) is False

    second = manager.current()
    assert second.value == "second"
    assert manager.rotate().value == "third"
    assert manager.redeem(second.value) is False


def test_pair_url_quotes_the_code() -> None:
    assert pair_url("192.168.1.50", 8080, "a/b c") == "http://192.168.1.50:8080/pair/a%2Fb%20c"


def test_qr_data_uri_is_an_svg() -> None:
    uri = qr_data_uri("http://192.168.1.50:8080/pair/abc")
    assert uri.startswith("data:image/svg+xml")
    decoded = unquote(uri)
    assert "<svg" in decoded
    assert "192.168.1.50" not in decoded


def test_detect_lan_addresses_filters_and_ranks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("stow.web.pairing._default_route_address", lambda: "10.0.0.8")
    monkeypatch.setattr(
        "stow.web.pairing._hostname_addresses",
        lambda: [
            "127.0.0.1",
            "169.254.10.4",
            "172.17.0.1",
            "100.101.102.103",
            "192.168.0.44",
            "8.8.8.8",
            "10.0.0.8",
        ],
    )
    assert detect_lan_addresses() == ["192.168.0.44", "10.0.0.8", "100.101.102.103"]


def test_detect_lan_addresses_ignores_garbage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("stow.web.pairing._default_route_address", lambda: "not-an-ip")
    monkeypatch.setattr("stow.web.pairing._hostname_addresses", lambda: [])
    assert detect_lan_addresses() == []


def test_pairing_candidates_dedupe_and_skip_wildcards(tmp_path: Path) -> None:
    config = Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        host="0.0.0.0",
        token="secret",
        public_host="stow.local",
    )
    candidates = pairing_candidates(config, request_host="192.168.1.50")
    assert candidates[0] == "stow.local"
    assert "192.168.1.50" in candidates
    assert len(candidates) == len(set(candidates))


def test_pairing_status_requires_token_when_enabled(tmp_path: Path, lan: None) -> None:
    app = build_app(tmp_path, host="0.0.0.0", token="secret")
    client = app.test_client()
    assert client.get("/api/pairing").status_code == 401

    response = client.get("/api/pairing", headers={"X-Stow-Token": "secret"})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["enabled"] is True
    assert payload["host"] == LAN_IP
    assert payload["url"].startswith(f"http://{LAN_IP}:8080/pair/")
    assert payload["qr"].startswith("data:image/svg+xml")
    assert payload["expires_in"] > 0
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Robots-Tag"] == "noindex"


def test_pairing_status_off_for_loopback(tmp_path: Path) -> None:
    app = build_app(tmp_path, token="secret")
    response = app.test_client().get("/api/pairing", headers={"X-Stow-Token": "secret"})
    payload = response.get_json()
    assert payload["enabled"] is False
    assert payload["reason"] == "phone_access_off"
    assert payload["managed"] is False
    assert payload["url"] is None


def test_pairing_status_reports_container_hint(tmp_path: Path) -> None:
    app = build_app(tmp_path)
    payload = app.test_client().get("/api/pairing").get_json()
    assert payload["enabled"] is False
    assert payload["reason"] == "token_required"


def test_pairing_status_reports_missing_network_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("stow.web.pairing.detect_lan_addresses", list)
    app = build_app(tmp_path, host="0.0.0.0", token="secret")
    payload = app.test_client().get("/api/pairing", headers={"X-Stow-Token": "secret"}).get_json()
    assert payload["enabled"] is True
    assert payload["url"] is None
    assert "network address" in payload["error"]


def test_pairing_status_has_no_warning_on_native_hosts(
    tmp_path: Path, lan: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("stow.web.pairing.is_wsl", lambda: False)
    app = build_app(tmp_path, host="0.0.0.0", token="secret")
    payload = app.test_client().get("/api/pairing", headers={"X-Stow-Token": "secret"}).get_json()
    assert payload["warning"] is None


def test_pairing_status_warns_inside_wsl(
    tmp_path: Path, lan: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("stow.web.pairing.is_wsl", lambda: True)
    app = build_app(tmp_path, host="0.0.0.0", token="secret")
    payload = app.test_client().get("/api/pairing", headers={"X-Stow-Token": "secret"}).get_json()
    assert "WSL" in payload["warning"]


def test_pairing_status_wsl_warning_is_suppressed_by_public_host(
    tmp_path: Path, lan: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("stow.web.pairing.is_wsl", lambda: True)
    app = build_app(
        tmp_path,
        host="0.0.0.0",
        token="secret",
        public_host="192.168.1.50",
    )
    payload = app.test_client().get("/api/pairing", headers={"X-Stow-Token": "secret"}).get_json()
    assert payload["warning"] is None


def test_pairing_host_can_be_chosen(tmp_path: Path, lan: None) -> None:
    app = build_app(tmp_path, host="0.0.0.0", token="secret")
    payload = (
        app.test_client()
        .get("/api/pairing?host=10.0.0.5", headers={"X-Stow-Token": "secret"})
        .get_json()
    )
    assert payload["host"] == "10.0.0.5"
    assert "10.0.0.5" in payload["url"]

    payload = (
        app.test_client()
        .get("/api/pairing?host=not%20a%20host", headers={"X-Stow-Token": "secret"})
        .get_json()
    )
    assert payload["host"] == LAN_IP


def test_pairing_code_rotates(tmp_path: Path, lan: None) -> None:
    app = build_app(tmp_path, host="0.0.0.0", token="secret")
    client = app.test_client()
    headers = {"X-Stow-Token": "secret"}
    first = client.get("/api/pairing", headers=headers).get_json()["url"]
    response = client.post("/api/pairing/code", headers=headers)
    assert response.status_code == 202
    second = response.get_json()["url"]
    assert first != second


def test_token_guard_accepts_cookie(tmp_path: Path) -> None:
    app = build_app(tmp_path, token="secret")
    client = app.test_client()
    assert client.get("/api/settings").status_code == 401

    client.set_cookie(COOKIE_NAME, "secret")
    assert client.get("/api/settings").status_code == 200


def test_pair_page_sets_cookie_and_consumes_code(tmp_path: Path, lan: None) -> None:
    app = build_app(tmp_path, host="0.0.0.0", token="secret")
    client = app.test_client()
    code = app.extensions["stow_pairing"].current().value

    response = client.get(f"/pair/{code}")
    assert response.status_code == 303
    assert response.headers["Location"] == "/"
    cookie = response.headers["Set-Cookie"]
    assert f"{COOKIE_NAME}=secret" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert response.headers["Cache-Control"] == "no-store"

    assert client.get("/api/settings").status_code == 200
    assert client.get(f"/pair/{code}").status_code == 410


def test_pair_page_rejects_unknown_code(tmp_path: Path, lan: None) -> None:
    app = build_app(tmp_path, host="0.0.0.0", token="secret")
    response = app.test_client().get("/pair/nope")
    assert response.status_code == 410
    assert b"expired" in response.data


def test_pair_page_when_phone_access_is_off(tmp_path: Path) -> None:
    app = build_app(tmp_path)
    response = app.test_client().get("/pair/anything")
    assert response.status_code == 410
    assert b"Phone access" in response.data


def test_enable_and_disable_phone_access(tmp_path: Path, lan: None) -> None:
    app = build_app(tmp_path)
    controller = FakeController(app)
    app.extensions["stow_phone_access"] = controller
    client = app.test_client()

    response = client.post("/api/pairing/enable")
    assert response.status_code == 202
    payload = response.get_json()
    assert payload["enabled"] is True
    assert payload["managed"] is True
    assert controller.enable_calls == 1
    assert COOKIE_NAME in response.headers["Set-Cookie"]
    assert client.get("/api/settings").status_code == 200

    response = client.post("/api/pairing/disable")
    assert response.status_code == 202
    payload = response.get_json()
    assert payload["enabled"] is False
    assert controller.disable_calls == 1
    assert "Expires=Thu, 01 Jan 1970" in response.headers["Set-Cookie"]
    assert client.get("/api/settings").status_code == 200


def test_enable_without_controller_returns_guidance(tmp_path: Path) -> None:
    app = build_app(tmp_path)
    response = app.test_client().post("/api/pairing/enable")
    assert response.status_code == 409
    payload = response.get_json()["error"]
    assert payload["code"] == "pairing_unavailable"
    assert "STOW_HOST" in payload["hint"]


def test_phone_cannot_change_phone_access(tmp_path: Path) -> None:
    app = build_app(tmp_path, host="0.0.0.0", token="secret")
    app.extensions["stow_phone_access"] = FakeController(app)
    client = app.test_client()
    headers = {"X-Stow-Token": "secret"}
    remote = {"REMOTE_ADDR": "192.168.1.77"}

    response = client.post("/api/pairing/enable", headers=headers, environ_overrides=remote)
    assert response.status_code == 409
    response = client.post("/api/pairing/disable", headers=headers, environ_overrides=remote)
    assert response.status_code == 409


def test_status_marks_remote_requests_as_phone(tmp_path: Path, lan: None) -> None:
    app = build_app(tmp_path, host="0.0.0.0", token="secret")
    client = app.test_client()
    payload = client.get(
        "/api/pairing",
        headers={"X-Stow-Token": "secret"},
        environ_overrides={"REMOTE_ADDR": "192.168.1.77"},
    ).get_json()
    assert payload["phone"] is True
    assert payload["this_device"] is False


def test_disconnect_clears_cookie(tmp_path: Path) -> None:
    app = build_app(tmp_path, token="secret")
    client = app.test_client()
    client.set_cookie(COOKIE_NAME, "secret")
    response = client.post("/api/pairing/disconnect")
    assert response.status_code == 204
    assert "Expires=Thu, 01 Jan 1970" in response.headers["Set-Cookie"]
    assert client.get("/api/settings").status_code == 401


def test_pairing_candidates_accepts_public_host(tmp_path: Path) -> None:
    config = Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        public_host="STOW.LOCAL",
    )
    assert config.public_host == "stow.local"


def test_pairing_candidates_accepts_ip_public_host(tmp_path: Path) -> None:
    config = Config(
        data_dir=tmp_path / "data",
        download_dir=tmp_path / "downloads",
        public_host="192.168.1.50",
    )
    assert str(ipaddress.IPv4Address(config.public_host or "")) == "192.168.1.50"
