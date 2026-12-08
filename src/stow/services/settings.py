from __future__ import annotations

import contextlib
import logging
import os
import tempfile
import threading
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from stow.config import COOKIES_FILENAME
from stow.desktop_settings import DesktopSettingsStore
from stow.domain.errors import BadRequest, Conflict

log = logging.getLogger(__name__)

MAX_COOKIE_BYTES = 512 * 1024


def _reject(message: str, hint: str) -> BadRequest:
    return BadRequest(message, hint=hint)


def validate_netscape_cookies(raw: bytes) -> int:
    """Return the number of cookie rows in a Netscape ``cookies.txt``.

    Only the shape is checked: seven tab-separated fields per cookie. The
    contents are never logged. ``#HttpOnly_`` is a cookie prefix used by
    browser exports, not a comment.
    """
    if not raw:
        raise _reject(
            "That file is empty.",
            "Export cookies as a Netscape cookies.txt file and try again.",
        )
    if len(raw) > MAX_COOKIE_BYTES:
        raise _reject(
            "That cookies file is too large.",
            "The limit is 512 KB. Export only the sites you need.",
        )
    if b"\x00" in raw:
        raise _reject(
            "That doesn't look like a cookies.txt file.",
            "Choose the Netscape cookies.txt export from your browser extension.",
        )
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _reject(
            "That cookies file isn't readable text.",
            "Choose the Netscape cookies.txt export from your browser extension.",
        ) from exc

    count = 0
    for line in text.splitlines():
        if not line.strip():
            continue
        candidate = line
        if candidate.startswith("#HttpOnly_"):
            candidate = candidate[len("#HttpOnly_") :]
        elif candidate.startswith("#"):
            continue
        fields = candidate.split("\t")
        if len(fields) != 7:
            raise _reject(
                "That cookies file isn't in Netscape format.",
                "Each cookie needs seven tab-separated fields. Re-export as cookies.txt.",
            )
        domain, _include_subdomains, _path, _secure, expiry, name, _value = fields
        if not domain.strip() or not name.strip():
            raise _reject(
                "That cookies file has an incomplete cookie.",
                "Re-export the cookies and try again.",
            )
        if expiry and not expiry.strip().isdigit():
            raise _reject(
                "That cookies file has an invalid expiry.",
                "Re-export the cookies and try again.",
            )
        count += 1

    if count == 0:
        raise _reject(
            "That file doesn't contain any cookies.",
            "Export cookies as a Netscape cookies.txt file and try again.",
        )
    return count


def _write_private(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent,
        prefix=".cookies-",
        suffix=".tmp",
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(raw)
        with contextlib.suppress(OSError):
            os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        with contextlib.suppress(OSError):
            if os.path.exists(temporary):
                os.unlink(temporary)


class SettingsService:
    """Runtime-editable local preferences.

    The allow-any-url switch is read on every request so toggling it does not
    require a restart. Cookie status is read from disk on demand, which also
    lets an imported file take effect for the next job.
    """

    def __init__(
        self,
        *,
        data_dir: Path,
        store: DesktopSettingsStore,
        allow_any_url: bool,
        explicit_cookies_file: Path | None = None,
        cookies_managed: bool = True,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._store = store
        self._allow_any_url = allow_any_url
        self._explicit_cookies_file = (
            Path(explicit_cookies_file) if explicit_cookies_file is not None else None
        )
        self._cookies_managed = cookies_managed
        self._cookies_target = self._data_dir / COOKIES_FILENAME
        self._lock = threading.Lock()

    @property
    def allow_any_url(self) -> bool:
        with self._lock:
            return self._allow_any_url

    def set_allow_any_url(self, enabled: bool) -> bool:
        with self._lock:
            current = self._store.load()
            self._store.save(replace(current, allow_any_url=enabled))
            self._allow_any_url = enabled
            log.info("event=settings.allow_any_url enabled=%s", enabled)
            return enabled

    @property
    def cookies_managed(self) -> bool:
        """False when STOW_COOKIES_FILE owns the cookie source."""
        return self._cookies_managed

    @property
    def cookies_target(self) -> Path:
        return self._cookies_target

    def _effective_cookies_file(self) -> Path | None:
        if not self._cookies_managed:
            return self._explicit_cookies_file
        return self._cookies_target if self._cookies_target.is_file() else None

    def cookies_status(self) -> dict[str, object]:
        path = self._effective_cookies_file()
        configured = path is not None and path.is_file()
        updated_at: str | None = None
        if configured and path is not None:
            try:
                modified = path.stat().st_mtime
            except OSError:
                configured = False
            else:
                updated_at = (
                    datetime.fromtimestamp(modified, UTC)
                    .isoformat(timespec="seconds")
                    .replace("+00:00", "Z")
                )
        return {
            "configured": configured,
            "updated_at": updated_at,
            "managed": self.cookies_managed,
        }

    def import_cookies(self, raw: bytes) -> dict[str, object]:
        if not self.cookies_managed:
            raise Conflict(
                "Cookies are managed by STOW_COOKIES_FILE.",
                hint="Replace that file directly, or remove the variable and use Settings.",
            )
        count = validate_netscape_cookies(raw)
        _write_private(self._cookies_target, raw)
        log.info("event=settings.cookies_imported count=%s", count)
        return self.cookies_status()

    def remove_cookies(self) -> None:
        if not self.cookies_managed:
            raise Conflict(
                "Cookies are managed by STOW_COOKIES_FILE.",
                hint="Remove that file yourself, or unset the variable and use Settings.",
            )
        with contextlib.suppress(FileNotFoundError):
            self._cookies_target.unlink()
        log.info("event=settings.cookies_removed")


__all__ = [
    "MAX_COOKIE_BYTES",
    "SettingsService",
    "validate_netscape_cookies",
]
