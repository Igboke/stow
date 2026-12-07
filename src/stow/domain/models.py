from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar
from uuid import uuid4

from stow.domain.enums import ErrorCode, JobKind, JobStatus, QualityPreset
from stow.domain.errors import InvalidTransition


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid4().hex


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _has(value: str | None) -> bool:
    return value not in (None, "", "none")


_DIMENSIONS_RE = re.compile(r"^\d{2,5}x\d{2,5}$")


def _has_dimensions(value: str | None) -> bool:
    return value is not None and _DIMENSIONS_RE.fullmatch(value) is not None


@dataclass(frozen=True, slots=True)
class FormatInfo:
    """A normalized subset of one yt-dlp format."""

    id: str
    ext: str
    resolution: str | None = None
    height: int | None = None
    fps: float | None = None
    vcodec: str | None = None
    acodec: str | None = None
    filesize: int | None = None
    note: str | None = None

    @property
    def is_audio_only(self) -> bool:
        # Some HLS extractors report audio tracks without an acodec value but
        # do set resolution to "audio only".
        return not _has(self.vcodec) and (_has(self.acodec) or self.resolution == "audio only")

    @property
    def is_video_only(self) -> bool:
        return _has(self.vcodec) and not _has(self.acodec)

    @property
    def is_progressive(self) -> bool:
        if _has(self.vcodec) and _has(self.acodec):
            return True
        # yt-dlp leaves both codecs unset for some combined HTTP formats. A
        # dimension-shaped resolution still tells us it carries video.
        return not _has(self.vcodec) and not _has(self.acodec) and _has_dimensions(self.resolution)


@dataclass(frozen=True, slots=True)
class PresetInfo:
    id: QualityPreset
    label: str
    height: int | None = None
    filesize: int | None = None


@dataclass(frozen=True, slots=True)
class PlaylistEntry:
    index: int
    id: str
    title: str
    duration: int | None = None
    thumbnail: str | None = None
    url: str = ""


@dataclass(frozen=True, slots=True)
class VideoInfo:
    id: str
    title: str
    channel: str | None
    duration: int | None
    thumbnail: str | None
    webpage_url: str
    formats: tuple[FormatInfo, ...] = ()
    presets: tuple[PresetInfo, ...] = ()
    available_modes: tuple[JobKind, ...] = (JobKind.VIDEO,)
    playlist_id: str | None = None
    is_live: bool = False
    age_limit: int = 0

    kind: ClassVar[str] = "video"


@dataclass(frozen=True, slots=True)
class PlaylistInfo:
    id: str
    title: str
    channel: str | None
    count: int
    duration: int | None
    thumbnail: str | None
    webpage_url: str
    entries: tuple[PlaylistEntry, ...] = ()
    truncated: bool = False
    available_modes: tuple[JobKind, ...] = (JobKind.PLAYLIST,)

    kind: ClassVar[str] = "playlist"


@dataclass(frozen=True, slots=True)
class DownloadOptions:
    skip_existing: bool = True
    write_thumbnail: bool = False
    embed_metadata: bool = False


@dataclass(frozen=True, slots=True)
class DownloadRequest:
    url: str
    kind: JobKind
    quality: QualityPreset
    job_id: str = ""
    custom_format: str | None = None
    playlist_items: str | None = None
    options: DownloadOptions = field(default_factory=DownloadOptions)
    output_dir: Path | None = None
    archive_path: Path | None = None


@dataclass(frozen=True, slots=True)
class DownloadResult:
    paths: tuple[Path, ...]
    title: str | None = None


@dataclass(frozen=True, slots=True)
class JobError:
    code: ErrorCode
    message: str
    hint: str | None = None

    def to_dict(self) -> dict[str, str]:
        payload = {"code": self.code.value, "message": self.message}
        if self.hint:
            payload["hint"] = self.hint
        return payload


@dataclass(frozen=True, slots=True)
class ProgressUpdate:
    item_fraction: float | None = None
    overall_progress: float | None = None
    downloaded_bytes: int | None = None
    total_bytes: int | None = None
    speed: int | None = None
    eta: int | None = None
    current_title: str | None = None
    current_index: int | None = None
    total_items: int | None = None


_LEGAL_TRANSITIONS: dict[JobStatus, frozenset[JobStatus]] = {
    JobStatus.QUEUED: frozenset({JobStatus.RUNNING, JobStatus.CANCELLED}),
    JobStatus.RUNNING: frozenset({JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}),
    JobStatus.FAILED: frozenset({JobStatus.QUEUED}),
    JobStatus.CANCELLED: frozenset({JobStatus.QUEUED}),
    JobStatus.COMPLETED: frozenset(),
}

_TERMINAL = frozenset({JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED})


@dataclass(slots=True)
class Job:
    id: str
    url: str
    kind: JobKind
    quality: QualityPreset
    title: str | None = None
    custom_format: str | None = None
    playlist_items: str | None = None
    options: DownloadOptions = field(default_factory=DownloadOptions)
    status: JobStatus = JobStatus.QUEUED
    progress: float = 0.0
    speed: int | None = None
    eta: int | None = None
    downloaded_bytes: int | None = None
    total_bytes: int | None = None
    current_title: str | None = None
    current_index: int | None = None
    total_items: int | None = None
    output_dir: str | None = None
    error: JobError | None = None
    cancel_requested: bool = False
    created_at: datetime = field(default_factory=utcnow)
    started_at: datetime | None = None
    finished_at: datetime | None = None

    @property
    def is_terminal(self) -> bool:
        return self.status in _TERMINAL

    @property
    def is_active(self) -> bool:
        return self.status in {JobStatus.QUEUED, JobStatus.RUNNING}

    def transition_to(self, new_status: JobStatus) -> None:
        """Move to a new status, enforcing the job state machine."""
        if new_status is self.status:
            return
        if new_status not in _LEGAL_TRANSITIONS[self.status]:
            raise InvalidTransition(
                f"Job {self.id} cannot move from {self.status.value} to {new_status.value}."
            )

        self.status = new_status

        if new_status is JobStatus.RUNNING:
            self.started_at = self.started_at or utcnow()
            self.finished_at = None
        elif new_status is JobStatus.QUEUED:
            self.started_at = None
            self.finished_at = None
            self.cancel_requested = False
            self.error = None
        elif new_status in _TERMINAL:
            self.finished_at = utcnow()
            self.cancel_requested = False

    def apply_progress(self, update: ProgressUpdate) -> None:
        if update.overall_progress is not None:
            # Progress is monotonic within a run: yt-dlp can report a lower
            # fraction when it switches streams, and the UI must not jump back.
            self.progress = max(self.progress, min(max(update.overall_progress, 0.0), 100.0))
        if update.downloaded_bytes is not None:
            self.downloaded_bytes = update.downloaded_bytes
        if update.total_bytes is not None:
            self.total_bytes = update.total_bytes
        if update.speed is not None:
            self.speed = update.speed
        if update.eta is not None:
            self.eta = update.eta
        if update.current_title is not None:
            self.current_title = update.current_title
        if update.current_index is not None:
            self.current_index = update.current_index
        if update.total_items is not None:
            self.total_items = update.total_items

    def mark_failed(self, error: JobError) -> None:
        self.error = error
        self.transition_to(JobStatus.FAILED)

    def retry(self) -> None:
        if self.status not in {JobStatus.FAILED, JobStatus.CANCELLED}:
            raise InvalidTransition(f"Job {self.id} cannot be retried from {self.status.value}.")
        self.transition_to(JobStatus.QUEUED)
        self.progress = 0.0
        self.speed = None
        self.eta = None
        self.downloaded_bytes = None
        self.total_bytes = None
        self.current_title = None
        self.current_index = None
        self.total_items = None
        self.output_dir = None

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "url": self.url,
            "kind": self.kind.value,
            "quality": self.quality.value,
            "title": self.title,
            "custom_format": self.custom_format,
            "playlist_items": self.playlist_items,
            "status": self.status.value,
            "progress": round(self.progress, 1),
            "speed": self.speed,
            "eta": self.eta,
            "downloaded_bytes": self.downloaded_bytes,
            "total_bytes": self.total_bytes,
            "current_title": self.current_title,
            "current_index": self.current_index,
            "total_items": self.total_items,
            "output_dir": self.output_dir,
            "cancel_requested": self.cancel_requested,
            "error": self.error.to_dict() if self.error else None,
            "created_at": iso(self.created_at),
            "started_at": iso(self.started_at),
            "finished_at": iso(self.finished_at),
        }


@dataclass(frozen=True, slots=True)
class FileRecord:
    id: str
    job_id: str | None
    title: str
    filename: str
    relative_path: str
    size: int
    mime: str
    created_at: datetime = field(default_factory=utcnow)

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "job_id": self.job_id,
            "title": self.title,
            "filename": self.filename,
            "relative_path": self.relative_path,
            "size": self.size,
            "mime": self.mime,
            "created_at": iso(self.created_at),
        }
