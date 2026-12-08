from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

STATE_FILE = "desktop.json"


@dataclass(frozen=True, slots=True)
class DesktopSettings:
    """Preferences owned by the person using this Stow installation.

    ``allow_any_url`` is tri-state on purpose. ``None`` means "no saved
    choice", so ``STOW_ALLOW_ANY_URL`` still applies. Once someone flips the
    switch in Settings, the boolean overrides the environment on later starts.
    """

    phone_access: bool = False
    token: str | None = None
    allow_any_url: bool | None = None


class DesktopSettingsStore:
    """Small, private JSON file for local Stow preferences."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> DesktopSettings:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return DesktopSettings()
        except (OSError, ValueError, TypeError):
            log.warning("event=desktop.settings_unreadable path=%s", self.path)
            return DesktopSettings()
        if not isinstance(raw, dict):
            log.warning("event=desktop.settings_invalid path=%s", self.path)
            return DesktopSettings()
        token = raw.get("token")
        if not isinstance(token, str) or not token.strip():
            token = None
        allow_any_url = raw.get("allow_any_url")
        if not isinstance(allow_any_url, bool):
            allow_any_url = None
        phone_access = bool(raw.get("phone_access"))
        if phone_access and token is None:
            log.warning("event=desktop.settings_missing_token path=%s", self.path)
            return DesktopSettings(allow_any_url=allow_any_url)
        return DesktopSettings(
            phone_access=phone_access,
            token=token,
            allow_any_url=allow_any_url,
        )

    def save(self, settings: DesktopSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            dir=self.path.parent,
            prefix=".desktop-",
            suffix=".json",
        )
        try:
            payload: dict[str, object] = {
                "phone_access": settings.phone_access,
                "token": settings.token,
            }
            if settings.allow_any_url is not None:
                payload["allow_any_url"] = settings.allow_any_url
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
            with contextlib.suppress(OSError):
                os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


__all__ = ["STATE_FILE", "DesktopSettings", "DesktopSettingsStore"]
