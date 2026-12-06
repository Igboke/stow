from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from stow.domain.enums import JobKind
from stow.domain.models import (
    DownloadRequest,
    DownloadResult,
    PlaylistInfo,
    ProgressUpdate,
    VideoInfo,
)

ProgressCallback = Callable[[ProgressUpdate], None]
CancelCheck = Callable[[], bool]


class Downloader(Protocol):
    """The download engine the app depends on.

    ``yt-dlp`` is one implementation; tests use a fake. Keeping the adapter
    behind this interface is what lets the worker and API be tested without a
    network connection.
    """

    def resolve(self, url: str, kind: JobKind) -> VideoInfo | PlaylistInfo:
        """Read metadata for a canonical URL without downloading anything."""
        ...

    def resolve_any(self, url: str) -> VideoInfo | PlaylistInfo:
        """Read metadata for a non-YouTube URL and infer its media kind."""
        ...

    def download(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback,
        is_cancelled: CancelCheck,
    ) -> DownloadResult:
        """Download one request, reporting progress and polling cancellation."""
        ...

    def version(self) -> str:
        """The engine version, shown in health and support output."""
        ...

    def ffmpeg_available(self) -> bool:
        """Whether merging and audio extraction are available."""
        ...
