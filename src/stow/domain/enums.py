from __future__ import annotations

from enum import StrEnum


class UrlKind(StrEnum):
    """What a pasted URL points at."""

    VIDEO = "video"
    PLAYLIST = "playlist"
    AMBIGUOUS = "ambiguous"
    UNKNOWN = "unknown"


class ResolveMode(StrEnum):
    """How the caller wants an ambiguous URL interpreted."""

    AUTO = "auto"
    VIDEO = "video"
    PLAYLIST = "playlist"


class JobKind(StrEnum):
    VIDEO = "video"
    PLAYLIST = "playlist"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class QualityPreset(StrEnum):
    BEST = "best"
    P1080 = "1080"
    P720 = "720"
    P480 = "480"
    AUDIO = "audio"
    CUSTOM = "custom"


class ErrorCode(StrEnum):
    BAD_REQUEST = "bad_request"
    INVALID_URL = "invalid_url"
    UNSUPPORTED_URL = "unsupported_url"
    UNAVAILABLE = "unavailable"
    PRIVATE = "private"
    AGE_RESTRICTED = "age_restricted"
    BOT_CHECK = "bot_check"
    FORBIDDEN = "forbidden"
    FFMPEG_MISSING = "ffmpeg_missing"
    DISK_FULL = "disk_full"
    RESOLVE_FAILED = "resolve_failed"
    DOWNLOAD_FAILED = "download_failed"
    NO_MEDIA = "no_media"
    FORMAT_UNAVAILABLE = "format_unavailable"
    INTERRUPTED = "interrupted"
    INVALID_QUALITY = "invalid_quality"
    INVALID_PLAYLIST_ITEMS = "invalid_playlist_items"
    INVALID_PATH = "invalid_path"
    UNAUTHORIZED = "unauthorized"
    PAIRING_UNAVAILABLE = "pairing_unavailable"
    LOCAL_ONLY = "local_only"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    INTERNAL_ERROR = "internal_error"
    WORKER_UNAVAILABLE = "worker_unavailable"
    TIMEOUT = "timeout"
