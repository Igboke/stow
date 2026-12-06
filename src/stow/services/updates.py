from __future__ import annotations

import json
import logging
import re
import urllib.request
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from stow import __version__

log = logging.getLogger(__name__)

STOW_RELEASE_API = "https://api.github.com/repos/Igboke/stow/releases/latest"
STOW_RELEASES_PAGE = "https://github.com/Igboke/stow/releases/latest"
YTDLP_PYPI_API = "https://pypi.org/pypi/yt-dlp/json"
YTDLP_PROJECT_PAGE = "https://pypi.org/project/yt-dlp/"
TIMEOUT_SECONDS = 6.0
USER_AGENT = f"Stow/{__version__}"

JsonFetcher = Callable[[str], Mapping[str, Any]]
_VERSION_RE = re.compile(r"\d+")


def _fetch_json(url: str) -> Mapping[str, Any]:
    request = urllib.request.Request(  # noqa: S310 - fixed HTTPS release endpoints
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
        payload: Any = json.load(response)
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object.")
    return payload


def version_key(value: str) -> tuple[int, ...]:
    """Turn ``v0.3.0`` or ``2026.12.01`` into a comparable integer tuple."""
    parts = tuple(int(part) for part in _VERSION_RE.findall(value))
    return parts or (0,)


def is_newer(latest: str, current: str) -> bool:
    left = version_key(latest)
    right = version_key(current)
    width = max(len(left), len(right))
    return left + (0,) * (width - len(left)) > right + (0,) * (width - len(right))


def _provider_result(
    *,
    current: str,
    latest: str | None,
    url: str,
    error: str | None,
) -> dict[str, object]:
    return {
        "current": current,
        "latest": latest,
        "update_available": bool(latest and is_newer(latest, current)),
        "url": url,
        "error": error,
    }


def _check_stow(current: str, fetch_json: JsonFetcher) -> dict[str, object]:
    try:
        payload = fetch_json(STOW_RELEASE_API)
        latest = payload.get("tag_name")
        if not isinstance(latest, str) or not latest.strip():
            raise ValueError("Release tag missing.")
        html_url = payload.get("html_url")
        url = (
            html_url
            if isinstance(html_url, str) and html_url.startswith("https://")
            else (STOW_RELEASES_PAGE)
        )
        return _provider_result(
            current=current,
            latest=latest.strip(),
            url=url,
            error=None,
        )
    except Exception as exc:  # Network, JSON, and GitHub rate-limit failures
        log.warning("event=update_check.failed target=stow error=%s", exc)
        return _provider_result(
            current=current,
            latest=None,
            url=STOW_RELEASES_PAGE,
            error="Couldn't check Stow releases.",
        )


def _check_ytdlp(current: str, fetch_json: JsonFetcher) -> dict[str, object]:
    try:
        payload = fetch_json(YTDLP_PYPI_API)
        info = payload.get("info")
        latest = info.get("version") if isinstance(info, Mapping) else None
        if not isinstance(latest, str) or not latest.strip():
            raise ValueError("Package version missing.")
        return _provider_result(
            current=current,
            latest=latest.strip(),
            url=YTDLP_PROJECT_PAGE,
            error=None,
        )
    except Exception as exc:  # Network, JSON, and PyPI failures
        log.warning("event=update_check.failed target=ytdlp error=%s", exc)
        return _provider_result(
            current=current,
            latest=None,
            url=YTDLP_PROJECT_PAGE,
            error="Couldn't check yt-dlp releases.",
        )


def check_updates(
    ytdlp_version: str,
    *,
    current_version: str = __version__,
    fetch_json: JsonFetcher = _fetch_json,
) -> dict[str, object]:
    """Check both release sources on demand; never installs anything."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        stow_future = pool.submit(_check_stow, current_version, fetch_json)
        ytdlp_future = pool.submit(_check_ytdlp, ytdlp_version, fetch_json)
        stow = stow_future.result()
        ytdlp = ytdlp_future.result()

    failures = int(stow["error"] is not None) + int(ytdlp["error"] is not None)
    status = "ok" if failures == 0 else "partial" if failures == 1 else "unavailable"
    return {
        "status": status,
        "checked_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "stow": stow,
        "ytdlp": ytdlp,
    }


__all__ = ["check_updates", "is_newer", "version_key"]
