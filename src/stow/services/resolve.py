from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from stow.domain.enums import JobKind, ResolveMode, UrlKind
from stow.domain.errors import ResolveFailed
from stow.domain.models import PlaylistInfo, VideoInfo
from stow.domain.urls import apply_mode, classify_url
from stow.ports.downloader import Downloader

ResolvedMedia = VideoInfo | PlaylistInfo


class ResolveService:
    """Validate a link, ask the engine, and return normalized metadata."""

    def __init__(
        self,
        downloader: Downloader,
        *,
        allow_any_url: bool | Callable[[], bool] = False,
    ) -> None:
        self._downloader = downloader
        self._allow_any_url = allow_any_url

    def _allow(self) -> bool:
        value = self._allow_any_url
        return value() if callable(value) else value

    def resolve(self, url: str, mode: ResolveMode = ResolveMode.AUTO) -> ResolvedMedia:
        parsed = classify_url(url, allow_any_url=self._allow())
        target = apply_mode(parsed, mode)

        if parsed.kind is UrlKind.UNKNOWN and target.kind is UrlKind.UNKNOWN:
            media = self._downloader.resolve_any(target.url)
            kind = JobKind.PLAYLIST if isinstance(media, PlaylistInfo) else JobKind.VIDEO
            return replace(media, available_modes=(kind,))

        kind = JobKind.VIDEO if target.kind is not UrlKind.PLAYLIST else JobKind.PLAYLIST
        media = self._downloader.resolve(target.url, kind)

        if kind is JobKind.VIDEO and not isinstance(media, VideoInfo):
            raise ResolveFailed("The site returned a playlist for a video link.")
        if kind is JobKind.PLAYLIST and not isinstance(media, PlaylistInfo):
            raise ResolveFailed("The site returned a video for a playlist link.")

        modes = (JobKind.VIDEO, JobKind.PLAYLIST) if parsed.kind is UrlKind.AMBIGUOUS else (kind,)

        return replace(media, available_modes=modes)


__all__ = ["ResolveService", "ResolvedMedia"]
