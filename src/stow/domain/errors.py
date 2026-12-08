from __future__ import annotations

from stow.domain.enums import ErrorCode


class StowError(Exception):
    """Base class for errors that can be shown to a user."""

    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    http_status: int = 500
    default_message: str = "Something went wrong."
    default_hint: str | None = None

    def __init__(self, message: str | None = None, *, hint: str | None = None) -> None:
        self.message = message or self.default_message
        self.hint = hint or self.default_hint
        super().__init__(self.message)

    def to_dict(self) -> dict[str, str]:
        payload = {"code": self.code.value, "message": self.message}
        if self.hint:
            payload["hint"] = self.hint
        return payload


class BadRequest(StowError):
    code = ErrorCode.BAD_REQUEST
    http_status = 400
    default_message = "The request could not be understood."


class InvalidUrl(StowError):
    code = ErrorCode.INVALID_URL
    http_status = 400
    default_message = "That link isn't a YouTube video or playlist."


class UnsupportedUrl(StowError):
    code = ErrorCode.UNSUPPORTED_URL
    http_status = 422
    default_message = "That link isn't supported."


class Unavailable(StowError):
    code = ErrorCode.UNAVAILABLE
    http_status = 422
    default_message = "YouTube says this video is unavailable."


class PrivateVideo(StowError):
    code = ErrorCode.PRIVATE
    http_status = 422
    default_message = "This video is private. You'll need access to it."


class AgeRestricted(StowError):
    code = ErrorCode.AGE_RESTRICTED
    http_status = 422
    default_message = "This video is age-restricted. Cookies may be required."


class BotCheck(StowError):
    code = ErrorCode.BOT_CHECK
    http_status = 422
    default_message = "YouTube asked for a sign-in check. Try again in a moment."


class Forbidden(StowError):
    code = ErrorCode.FORBIDDEN
    http_status = 422
    default_message = "YouTube refused the download. Try again in a moment."


class FfmpegMissing(StowError):
    code = ErrorCode.FFMPEG_MISSING
    http_status = 422
    default_message = "The video merger is missing. Reinstall Stow."


class DiskFull(StowError):
    code = ErrorCode.DISK_FULL
    http_status = 422
    default_message = "There isn't enough space. Free some disk and retry."


class ResolveFailed(StowError):
    code = ErrorCode.RESOLVE_FAILED
    http_status = 422
    default_message = "Couldn't read that link. Try again in a moment."


class DownloadFailed(StowError):
    code = ErrorCode.DOWNLOAD_FAILED
    http_status = 422
    default_message = "The download failed. Check your connection and retry."


class NoMedia(StowError):
    code = ErrorCode.NO_MEDIA
    http_status = 422
    default_message = "No downloadable video was found in that link."
    default_hint = "It may be a text or photo post, or media that needs a signed-in session."


class FormatUnavailable(StowError):
    code = ErrorCode.FORMAT_UNAVAILABLE
    http_status = 422
    default_message = "The site didn't offer a matching quality."
    default_hint = (
        "Start a new download with Best available or a lower quality. "
        "If Best available also fails, this site may not be supported."
    )


class InvalidQuality(StowError):
    code = ErrorCode.INVALID_QUALITY
    http_status = 422
    default_message = "That quality isn't available."


class InvalidPlaylistItems(StowError):
    code = ErrorCode.INVALID_PLAYLIST_ITEMS
    http_status = 422
    default_message = "That playlist selection isn't valid."


class InvalidPath(StowError):
    code = ErrorCode.INVALID_PATH
    http_status = 400
    default_message = "That file path isn't allowed."


class Unauthorized(StowError):
    code = ErrorCode.UNAUTHORIZED
    http_status = 401
    default_message = "This Stow needs its access token."


class PairingUnavailable(StowError):
    code = ErrorCode.PAIRING_UNAVAILABLE
    http_status = 409
    default_message = "Phone access can't be changed from this Stow window."


class LocalOnly(StowError):
    code = ErrorCode.LOCAL_ONLY
    http_status = 403
    default_message = "Change this setting on the computer running Stow."
    default_hint = "Settings are only editable from the computer itself, not from a phone."


class NotFound(StowError):
    code = ErrorCode.NOT_FOUND
    http_status = 404
    default_message = "That item doesn't exist."


class Conflict(StowError):
    code = ErrorCode.CONFLICT
    http_status = 409
    default_message = "That action can't be done right now."


class InvalidTransition(Conflict):
    default_message = "That job can't move to that state."


class PayloadTooLarge(StowError):
    code = ErrorCode.PAYLOAD_TOO_LARGE
    http_status = 413
    default_message = "That request is too large."


class WorkerUnavailable(StowError):
    code = ErrorCode.WORKER_UNAVAILABLE
    http_status = 503
    default_message = "The download service isn't running. Restart Stow."


class UpstreamTimeout(StowError):
    code = ErrorCode.TIMEOUT
    http_status = 504
    default_message = "That took too long. Try again."


class ConfigError(StowError):
    code = ErrorCode.INTERNAL_ERROR
    http_status = 500
    default_message = "Stow is misconfigured."


class DownloadCancelled(Exception):
    """Raised by the engine when a cooperative cancellation is honored."""


class InternalError(StowError):
    code = ErrorCode.INTERNAL_ERROR
    http_status = 500
    default_message = "Something went wrong inside Stow."
