from __future__ import annotations

import ipaddress
import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from platformdirs import user_data_dir, user_downloads_dir

from stow.domain.errors import ConfigError
from stow.logging import normalize_level

APP_NAME = "Stow"
APP_SLUG = "stow"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8080
DEFAULT_MAX_JOBS = 1
COOKIES_FILENAME = "cookies.txt"

_TRUE = frozenset({"1", "true", "yes", "on"})
_FALSE = frozenset({"0", "false", "no", "off", ""})


def _env(env: Mapping[str, str], key: str) -> str | None:
    value = env.get(key)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def parse_bool(value: str | None, *, default: bool = False) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in _TRUE:
        return True
    if normalized in _FALSE:
        return False
    raise ConfigError(f"Expected a boolean, got {value!r}.")


def parse_float(
    value: str | None, *, default: float, name: str, minimum: float, maximum: float
) -> float:
    if value is None:
        return default
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number.") from exc
    if not minimum <= parsed <= maximum:
        raise ConfigError(f"{name} must be between {minimum} and {maximum}.")
    return parsed


def parse_int(value: str | None, *, default: int, name: str, minimum: int, maximum: int) -> int:
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number.") from exc
    if not minimum <= parsed <= maximum:
        raise ConfigError(f"{name} must be between {minimum} and {maximum}.")
    return parsed


_HOSTNAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$")


def normalize_public_host(value: str | None) -> str | None:
    """Validate the address the phone should use to reach this Stow.

    Accepts an IPv4 address or a DNS name. Rejects schemes, ports, paths, and
    anything that could be spliced into a URL as more than a hostname.
    """
    if value is None:
        return None
    host = value.strip()
    if not host:
        return None
    if "://" in host or any(char in host for char in "/?#\\@"):
        raise ConfigError(
            "STOW_PUBLIC_HOST must be a hostname or IP address, without a scheme or path."
        )
    try:
        return str(ipaddress.IPv4Address(host))
    except ValueError:
        pass
    if ":" in host:
        raise ConfigError("STOW_PUBLIC_HOST must be an IPv4 address or a DNS name.")
    if len(host) > 253 or not _HOSTNAME.fullmatch(host):
        raise ConfigError("STOW_PUBLIC_HOST isn't a valid hostname or IPv4 address.")
    labels = host.split(".")
    if any(not label or len(label) > 63 or label[0] == "-" or label[-1] == "-" for label in labels):
        raise ConfigError("STOW_PUBLIC_HOST isn't a valid hostname or IPv4 address.")
    return host.lower()


log = logging.getLogger(__name__)


def resolve_cookies_file(explicit: Path | None, data_dir: Path) -> Path | None:
    """Pick the cookie file to use, if any.

    `STOW_COOKIES_FILE` wins when it points at a real file. Otherwise Stow
    looks for ``cookies.txt`` in its data directory, which is the only place a
    standalone user has to remember: no environment variable and no upload UI.

    A missing or unreadable explicit path is ignored with a warning rather than
    aborting startup. Cookies are an optional feature; failing to boot because
    one file is absent would take public downloads down with it.
    """
    if explicit is not None:
        path = Path(explicit).expanduser()
        if path.is_file():
            return path
        log.warning(
            "STOW_COOKIES_FILE points to a missing file (%s); continuing without it",
            path,
        )
    candidate = Path(data_dir).expanduser() / COOKIES_FILENAME
    if candidate.is_file():
        return candidate
    return None


def is_loopback(host: str) -> bool:
    """True for addresses that only accept local connections."""
    normalized = host.strip().lower()
    if normalized in {"localhost", "localhost.localdomain"}:
        return True
    if normalized == "::1":
        return True
    try:
        address = ipaddress.ip_address(normalized)
    except ValueError:
        return False
    return address.is_loopback


def default_data_dir() -> Path:
    return Path(user_data_dir(APP_NAME, appauthor=False, roaming=False))


def default_download_dir() -> Path:
    return Path(user_downloads_dir()) / APP_NAME


@dataclass(frozen=True, slots=True)
class Config:
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    data_dir: Path = field(default_factory=default_data_dir)
    download_dir: Path = field(default_factory=default_download_dir)
    token: str | None = None
    public_host: str | None = None
    max_jobs: int = DEFAULT_MAX_JOBS
    allow_any_url: bool = False
    allow_unauthenticated_bind: bool = False
    ffmpeg_path: str | None = None
    cookies_file: Path | None = None
    cookies_file_explicit: bool = False
    worker_enabled: bool = True
    log_level: str = "INFO"
    fake_downloader: bool = False
    fake_delay: float = 0.0
    resolve_timeout: int = 30

    def __post_init__(self) -> None:
        object.__setattr__(self, "host", self.host.strip() or DEFAULT_HOST)
        object.__setattr__(self, "data_dir", Path(self.data_dir).expanduser())
        object.__setattr__(self, "download_dir", Path(self.download_dir).expanduser())
        token = self.token.strip() if self.token else None
        object.__setattr__(self, "token", token)
        object.__setattr__(self, "public_host", normalize_public_host(self.public_host))
        object.__setattr__(self, "log_level", normalize_level(self.log_level))
        object.__setattr__(self, "cookies_file_explicit", self.cookies_file is not None)
        object.__setattr__(
            self, "cookies_file", resolve_cookies_file(self.cookies_file, self.data_dir)
        )

        if not 0 <= self.port <= 65535:
            raise ConfigError("STOW_PORT must be between 0 and 65535.")
        if self.max_jobs < 1:
            raise ConfigError("STOW_MAX_JOBS must be at least 1.")
        if self.resolve_timeout < 1:
            raise ConfigError("STOW_RESOLVE_TIMEOUT must be at least 1 second.")
        if not 0.0 <= self.fake_delay <= 30.0:
            raise ConfigError("STOW_FAKE_DELAY must be between 0 and 30 seconds.")
        if not is_loopback(self.host) and token is None and not self.allow_unauthenticated_bind:
            raise ConfigError(
                "Refusing to listen on a non-loopback address without STOW_TOKEN. "
                "Set STOW_TOKEN, bind to 127.0.0.1, or set "
                "STOW_ALLOW_UNAUTHENTICATED_BIND=1 only for a container-internal bind."
            )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Config:
        source = os.environ if env is None else env
        data_dir = _env(source, "STOW_DATA_DIR")
        download_dir = _env(source, "STOW_DOWNLOAD_DIR")
        return cls(
            host=_env(source, "STOW_HOST") or DEFAULT_HOST,
            port=parse_int(
                _env(source, "STOW_PORT"),
                default=DEFAULT_PORT,
                name="STOW_PORT",
                minimum=0,
                maximum=65535,
            ),
            data_dir=Path(data_dir) if data_dir else default_data_dir(),
            download_dir=Path(download_dir) if download_dir else default_download_dir(),
            token=_env(source, "STOW_TOKEN"),
            public_host=_env(source, "STOW_PUBLIC_HOST"),
            max_jobs=parse_int(
                _env(source, "STOW_MAX_JOBS"),
                default=DEFAULT_MAX_JOBS,
                name="STOW_MAX_JOBS",
                minimum=1,
                maximum=8,
            ),
            allow_any_url=parse_bool(_env(source, "STOW_ALLOW_ANY_URL")),
            allow_unauthenticated_bind=parse_bool(_env(source, "STOW_ALLOW_UNAUTHENTICATED_BIND")),
            ffmpeg_path=_env(source, "STOW_FFMPEG"),
            cookies_file=(
                Path(cookies) if (cookies := _env(source, "STOW_COOKIES_FILE")) else None
            ),
            worker_enabled=parse_bool(_env(source, "STOW_WORKER"), default=True),
            log_level=_env(source, "STOW_LOG_LEVEL") or "INFO",
            fake_downloader=parse_bool(_env(source, "STOW_FAKE")),
            fake_delay=parse_float(
                _env(source, "STOW_FAKE_DELAY"),
                default=0.0,
                name="STOW_FAKE_DELAY",
                minimum=0.0,
                maximum=30.0,
            ),
            resolve_timeout=parse_int(
                _env(source, "STOW_RESOLVE_TIMEOUT"),
                default=30,
                name="STOW_RESOLVE_TIMEOUT",
                minimum=1,
                maximum=300,
            ),
        )

    @property
    def db_path(self) -> Path:
        return self.data_dir / "stow.sqlite3"

    @property
    def archive_dir(self) -> Path:
        return self.data_dir / "archives"

    @property
    def default_cookies_file(self) -> Path:
        """The conventional import target, whether or not it exists yet."""
        return self.data_dir / COOKIES_FILENAME

    @property
    def log_path(self) -> Path:
        return self.data_dir / "stow.log"

    @property
    def url_for_browser(self) -> str:
        host = "127.0.0.1" if self.host in {"0.0.0.0", "::"} else self.host  # noqa: S104
        return f"http://{host}:{self.port}"

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.download_dir, self.archive_dir):
            try:
                path.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise ConfigError(f"Can't create {path}: {exc}") from exc
