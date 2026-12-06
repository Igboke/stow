from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from stow.services.updates import check_updates, is_newer, version_key

STOW_RELEASE = {
    "tag_name": "v0.3.0",
    "html_url": "https://github.com/Igboke/stow/releases/tag/v0.3.0",
}
PYPI_RELEASE = {"info": {"version": "2026.12.10"}}


def fake_fetch(payloads: Mapping[str, Any]):
    def fetch(url: str) -> Mapping[str, Any]:
        value = payloads["github"] if "github" in url else payloads["pypi"]
        if isinstance(value, Exception):
            raise value
        return value

    return fetch


def test_version_comparison_handles_tags_and_dates() -> None:
    assert version_key("v0.3.0") == (0, 3, 0)
    assert version_key("2026.12.01") == (2026, 12, 1)
    assert is_newer("v0.3.0", "0.2.0")
    assert is_newer("2026.12.10", "2026.12.9")
    assert not is_newer("2026.12.01", "2026.12.1")
    assert not is_newer("0.2.0", "0.2.0")


def test_check_updates_reports_both_updates() -> None:
    data = check_updates(
        "2026.12.01",
        current_version="0.2.0",
        fetch_json=fake_fetch({"github": STOW_RELEASE, "pypi": PYPI_RELEASE}),
    )

    assert data["status"] == "ok"
    assert data["stow"] == {
        "current": "0.2.0",
        "latest": "v0.3.0",
        "update_available": True,
        "url": "https://github.com/Igboke/stow/releases/tag/v0.3.0",
        "error": None,
    }
    assert data["ytdlp"]["update_available"] is True
    assert str(data["checked_at"]).endswith("Z")


def test_check_updates_reports_up_to_date() -> None:
    data = check_updates(
        "2026.12.10",
        current_version="0.3.0",
        fetch_json=fake_fetch({"github": STOW_RELEASE, "pypi": PYPI_RELEASE}),
    )
    assert data["status"] == "ok"
    assert data["stow"]["update_available"] is False
    assert data["ytdlp"]["update_available"] is False


def test_check_updates_keeps_partial_results() -> None:
    data = check_updates(
        "2026.12.01",
        current_version="0.2.0",
        fetch_json=fake_fetch({"github": STOW_RELEASE, "pypi": OSError("offline")}),
    )
    assert data["status"] == "partial"
    assert data["stow"]["update_available"] is True
    assert data["ytdlp"]["latest"] is None
    assert data["ytdlp"]["error"] == "Couldn't check yt-dlp releases."


def test_check_updates_handles_both_failures() -> None:
    data = check_updates(
        "2026.12.01",
        fetch_json=fake_fetch({"github": OSError("offline"), "pypi": ValueError("bad payload")}),
    )
    assert data["status"] == "unavailable"
    assert data["stow"]["error"] == "Couldn't check Stow releases."
    assert data["ytdlp"]["error"] == "Couldn't check yt-dlp releases."


def test_check_updates_rejects_missing_versions() -> None:
    data = check_updates(
        "2026.12.01",
        fetch_json=fake_fetch({"github": {}, "pypi": {"info": {}}}),
    )
    assert data["status"] == "unavailable"
    assert data["stow"]["latest"] is None
    assert data["ytdlp"]["latest"] is None


def test_updates_endpoint(client, monkeypatch) -> None:
    captured: list[str] = []

    def fake(version: str) -> dict[str, object]:
        captured.append(version)
        return {"status": "ok", "stow": {}, "ytdlp": {}, "checked_at": "now"}

    monkeypatch.setattr("stow.web.api.check_updates", fake)
    response = client.get("/api/updates")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"
    assert captured == ["fake-2026.01.01"]
