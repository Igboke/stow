from __future__ import annotations

from pathlib import Path

import pytest

from stow.config import (
    Config,
    default_data_dir,
    default_download_dir,
    is_loopback,
    parse_bool,
    parse_int,
)
from stow.domain.errors import ConfigError


def make_config(tmp_path: Path, **overrides: object) -> Config:
    values: dict[str, object] = {
        "data_dir": tmp_path / "data",
        "download_dir": tmp_path / "downloads",
    }
    values.update(overrides)
    return Config(**values)  # type: ignore[arg-type]


def test_default_config_is_loopback() -> None:
    config = Config.from_env({})
    assert config.host == "127.0.0.1"
    assert config.port == 8080
    assert config.max_jobs == 1
    assert config.token is None
    assert config.allow_any_url is False
    assert config.fake_downloader is False
    assert config.worker_enabled is True


def test_paths_derive_from_data_dir(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    assert config.db_path == tmp_path / "data" / "stow.sqlite3"
    assert config.archive_dir == tmp_path / "data" / "archives"
    assert config.log_path == tmp_path / "data" / "stow.log"
    assert config.url_for_browser == "http://127.0.0.1:8080"


def test_env_overrides(tmp_path: Path) -> None:
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    config = Config.from_env(
        {
            "STOW_HOST": "127.0.0.1",
            "STOW_PORT": "9000",
            "STOW_DATA_DIR": str(tmp_path / "data"),
            "STOW_DOWNLOAD_DIR": str(tmp_path / "dl"),
            "STOW_TOKEN": "  secret  ",
            "STOW_PUBLIC_HOST": " 192.168.1.50 ",
            "STOW_MAX_JOBS": "2",
            "STOW_ALLOW_ANY_URL": "yes",
            "STOW_ALLOW_UNAUTHENTICATED_BIND": "1",
            "STOW_FFMPEG": "/usr/bin/ffmpeg",
            "STOW_COOKIES_FILE": str(cookies),
            "STOW_LOG_LEVEL": "debug",
            "STOW_FAKE": "1",
            "STOW_FAKE_DELAY": "0.25",
            "STOW_WORKER": "0",
            "STOW_RESOLVE_TIMEOUT": "45",
        }
    )
    assert config.port == 9000
    assert config.token == "secret"
    assert config.public_host == "192.168.1.50"
    assert config.max_jobs == 2
    assert config.allow_any_url is True
    assert config.allow_unauthenticated_bind is True
    assert config.ffmpeg_path == "/usr/bin/ffmpeg"
    assert config.cookies_file == cookies
    assert config.log_level == "DEBUG"
    assert config.fake_downloader is True
    assert config.fake_delay == 0.25
    assert config.worker_enabled is False
    assert config.resolve_timeout == 45


def test_cookies_file_is_optional(tmp_path: Path) -> None:
    assert make_config(tmp_path).cookies_file is None
    config = Config.from_env(
        {
            "STOW_COOKIES_FILE": "  ",
            "STOW_DATA_DIR": str(tmp_path / "data"),
            "STOW_DOWNLOAD_DIR": str(tmp_path / "dl"),
        }
    )
    assert config.cookies_file is None


def test_default_cookies_file_is_known_before_it_exists(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    assert config.default_cookies_file == tmp_path / "data" / "cookies.txt"
    assert config.cookies_file_explicit is False

    explicit = make_config(tmp_path, cookies_file=tmp_path / "other.txt")
    assert explicit.cookies_file_explicit is True


def test_missing_cookies_file_is_ignored(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("WARNING"):
        config = make_config(tmp_path, cookies_file=tmp_path / "absent.txt")
    assert config.cookies_file is None
    assert "STOW_COOKIES_FILE" in caplog.text


def test_cookies_file_is_autodetected_in_the_data_dir(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    cookies = data / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

    assert make_config(tmp_path).cookies_file == cookies


def test_explicit_cookies_file_wins_over_the_data_dir(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "cookies.txt").write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    explicit = tmp_path / "other.txt"
    explicit.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

    assert make_config(tmp_path, cookies_file=explicit).cookies_file == explicit


def test_missing_explicit_cookies_file_falls_back_to_the_data_dir(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    cookies = data / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

    with caplog.at_level("WARNING"):
        config = make_config(tmp_path, cookies_file=tmp_path / "absent.txt")
    assert config.cookies_file == cookies


def test_empty_env_values_fall_back_to_defaults(tmp_path: Path) -> None:
    config = Config.from_env(
        {
            "STOW_HOST": "   ",
            "STOW_PORT": "",
            "STOW_DATA_DIR": str(tmp_path / "data"),
            "STOW_DOWNLOAD_DIR": str(tmp_path / "dl"),
            "STOW_LOG_LEVEL": "",
            "STOW_TOKEN": "  ",
        }
    )
    assert config.host == "127.0.0.1"
    assert config.port == 8080
    assert config.token is None
    assert config.log_level == "INFO"


def test_non_loopback_without_token_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        make_config(tmp_path, host="0.0.0.0")


def test_non_loopback_with_token_is_allowed(tmp_path: Path) -> None:
    config = make_config(tmp_path, host="0.0.0.0", token="secret")
    assert config.token == "secret"


def test_non_loopback_can_be_explicitly_trusted_for_containers(tmp_path: Path) -> None:
    config = make_config(
        tmp_path,
        host="0.0.0.0",
        allow_unauthenticated_bind=True,
    )
    assert config.token is None
    assert config.allow_unauthenticated_bind is True


def test_lan_ip_requires_token(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        make_config(tmp_path, host="192.168.1.10")
    assert make_config(tmp_path, host="192.168.1.10", token="t").token == "t"


def test_public_host_is_normalized(tmp_path: Path) -> None:
    config = make_config(tmp_path, public_host="  Example.COM  ")
    assert config.public_host == "example.com"
    assert make_config(tmp_path, public_host="  ").public_host is None
    assert make_config(tmp_path, public_host="192.168.1.50").public_host == "192.168.1.50"


@pytest.mark.parametrize(
    "value",
    [
        "http://192.168.1.50",
        "192.168.1.50:8080",
        "192.168.1.50/path",
        "stow local",
        "-stow.local",
        "stow..local",
        "fe80::1",
        "x" * 254,
    ],
)
def test_public_host_rejects_invalid_values(tmp_path: Path, value: str) -> None:
    with pytest.raises(ConfigError):
        make_config(tmp_path, public_host=value)


def test_url_for_browser_maps_wildcard_hosts(tmp_path: Path) -> None:
    assert make_config(tmp_path, host="0.0.0.0", token="t").url_for_browser == (
        "http://127.0.0.1:8080"
    )
    assert make_config(tmp_path, host="::", token="t").url_for_browser == ("http://127.0.0.1:8080")


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("127.0.0.1", True),
        ("127.5.5.5", True),
        ("localhost", True),
        ("LOCALHOST", True),
        ("::1", True),
        ("0.0.0.0", False),
        ("192.168.1.2", False),
        ("example.com", False),
        ("", False),
    ],
)
def test_is_loopback(host: str, expected: bool) -> None:
    assert is_loopback(host) is expected


@pytest.mark.parametrize(
    ("value", "default", "expected"),
    [
        (None, False, False),
        (None, True, True),
        ("1", False, True),
        ("true", False, True),
        ("YES", False, True),
        ("on", False, True),
        ("0", True, False),
        ("false", True, False),
        ("", True, False),
    ],
)
def test_parse_bool(value: str | None, default: bool, expected: bool) -> None:
    assert parse_bool(value, default=default) is expected


def test_parse_bool_rejects_garbage() -> None:
    with pytest.raises(ConfigError):
        parse_bool("maybe")


def test_parse_int() -> None:
    assert parse_int(None, default=3, name="X", minimum=1, maximum=5) == 3
    assert parse_int("4", default=3, name="X", minimum=1, maximum=5) == 4
    with pytest.raises(ConfigError):
        parse_int("six", default=3, name="X", minimum=1, maximum=5)
    with pytest.raises(ConfigError):
        parse_int("9", default=3, name="X", minimum=1, maximum=5)


def test_invalid_port_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        make_config(tmp_path, port=70000)
    with pytest.raises(ConfigError):
        Config.from_env({"STOW_PORT": "abc"})


def test_zero_port_allowed_for_tests(tmp_path: Path) -> None:
    assert make_config(tmp_path, port=0).port == 0


def test_invalid_max_jobs_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        make_config(tmp_path, max_jobs=0)


def test_invalid_resolve_timeout_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        make_config(tmp_path, resolve_timeout=0)


def test_ensure_dirs_creates_everything(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    config.ensure_dirs()
    assert config.data_dir.is_dir()
    assert config.download_dir.is_dir()
    assert config.archive_dir.is_dir()


def test_ensure_dirs_reports_failure(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    config = Config(data_dir=blocker / "data", download_dir=tmp_path / "dl")
    with pytest.raises(ConfigError):
        config.ensure_dirs()


def test_default_dirs_are_platform_specific() -> None:
    assert default_data_dir().name == "Stow"
    assert default_download_dir().name == "Stow"
