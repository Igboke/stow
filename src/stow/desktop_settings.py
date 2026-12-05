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
    phone_access: bool = False
    token: str | None = None


class DesktopSettingsStore:
    """Small, private JSON file for the standalone app's phone-access choice."""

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
        phone_access = bool(raw.get("phone_access"))
        if phone_access and token is None:
            log.warning("event=desktop.settings_missing_token path=%s", self.path)
            return DesktopSettings()
        return DesktopSettings(phone_access=phone_access, token=token)

    def save(self, settings: DesktopSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            dir=self.path.parent,
            prefix=".desktop-",
            suffix=".json",
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "phone_access": settings.phone_access,
                        "token": settings.token,
                    },
                    handle,
                )
            with contextlib.suppress(OSError):
                os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


__all__ = ["STATE_FILE", "DesktopSettings", "DesktopSettingsStore"]
