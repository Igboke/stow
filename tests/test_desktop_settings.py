from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from stow.desktop_settings import DesktopSettings, DesktopSettingsStore


def test_missing_settings_file_is_the_default(tmp_path: Path) -> None:
    store = DesktopSettingsStore(tmp_path / "desktop.json")
    assert store.load() == DesktopSettings(phone_access=False, token=None)


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "data" / "desktop.json"
    store = DesktopSettingsStore(path)
    store.save(DesktopSettings(phone_access=True, token="secret-token"))

    assert store.load() == DesktopSettings(phone_access=True, token="secret-token")
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "phone_access": True,
        "token": "secret-token",
    }
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600


def test_invalid_settings_fall_back_to_defaults(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "desktop.json"
    store = DesktopSettingsStore(path)
    path.write_text("{not json", encoding="utf-8")
    assert store.load() == DesktopSettings()
    assert "settings_unreadable" in caplog.text

    path.write_text("[1, 2]", encoding="utf-8")
    assert store.load() == DesktopSettings()
    assert "settings_invalid" in caplog.text


def test_enabled_without_token_is_discarded(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "desktop.json"
    path.write_text(json.dumps({"phone_access": True, "token": ""}), encoding="utf-8")
    assert DesktopSettingsStore(path).load() == DesktopSettings()
    assert "settings_missing_token" in caplog.text


def test_allow_any_url_is_tri_state(tmp_path: Path) -> None:
    path = tmp_path / "desktop.json"
    store = DesktopSettingsStore(path)

    store.save(DesktopSettings(allow_any_url=True))
    assert store.load().allow_any_url is True
    assert json.loads(path.read_text(encoding="utf-8"))["allow_any_url"] is True

    store.save(DesktopSettings(allow_any_url=False))
    assert store.load().allow_any_url is False

    store.save(DesktopSettings())
    assert store.load().allow_any_url is None
    assert "allow_any_url" not in json.loads(path.read_text(encoding="utf-8"))


def test_failed_save_does_not_leave_temporary_files(tmp_path: Path) -> None:
    path = tmp_path / "desktop.json"
    path.mkdir()
    store = DesktopSettingsStore(path)
    with pytest.raises(OSError):
        store.save(DesktopSettings(phone_access=False, token=None))
    assert list(tmp_path.iterdir()) == [path]
