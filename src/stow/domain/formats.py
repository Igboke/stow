from __future__ import annotations

import re

from stow.domain.enums import QualityPreset
from stow.domain.errors import InvalidPlaylistItems, InvalidQuality
from stow.domain.limits import MAX_PLAYLIST_SELECTION
from stow.domain.models import FormatInfo, PresetInfo

MAX_CUSTOM_FORMAT_LENGTH = 200
MAX_PLAYLIST_ITEMS_LENGTH = 2000
MAX_PLAYLIST_INDEX = 10_000

# yt-dlp selectors are a small expression language. Allow the characters used
# by real selectors, reject whitespace/control characters, and reject a leading
# dash so a value can never be mistaken for a command-line option.
_CUSTOM_FORMAT_RE = re.compile(r"^[A-Za-z0-9+_./\[\]=<>:,*()!?^$-]+$")
_PLAYLIST_TOKEN_RE = re.compile(r"^(\d+)(?:\s*-\s*(\d+))?$")

_HEIGHTS: dict[QualityPreset, int] = {
    QualityPreset.P1080: 1080,
    QualityPreset.P720: 720,
    QualityPreset.P480: 480,
}

_LABELS: dict[QualityPreset, str] = {
    QualityPreset.BEST: "Best available",
    QualityPreset.P1080: "1080p",
    QualityPreset.P720: "720p",
    QualityPreset.P480: "480p",
    QualityPreset.AUDIO: "Audio only (M4A)",
    QualityPreset.CUSTOM: "Custom format…",
}


def label_for(preset: QualityPreset) -> str:
    return _LABELS[preset]


def is_audio(quality: QualityPreset) -> bool:
    return quality is QualityPreset.AUDIO


def validate_custom_format(value: str | None) -> str:
    if value is None:
        raise InvalidQuality(
            "Choose a format ID for the custom quality.",
            hint="Use a yt-dlp format selector, e.g. 137+140.",
        )
    selector = value.strip()
    if not selector:
        raise InvalidQuality(
            "Enter a format ID for the custom quality.",
            hint="Use a yt-dlp format selector, e.g. 137+140.",
        )
    if len(selector) > MAX_CUSTOM_FORMAT_LENGTH:
        raise InvalidQuality("That format selector is too long.")
    if selector.startswith("-") or not _CUSTOM_FORMAT_RE.fullmatch(selector):
        raise InvalidQuality(
            "That format selector isn't valid.",
            hint="Use a yt-dlp format selector, e.g. 137+140.",
        )
    return selector


def selector_for(quality: QualityPreset, custom_format: str | None = None) -> str:
    """Map a preset to a yt-dlp format selector."""
    if quality is QualityPreset.BEST:
        return "bestvideo+bestaudio/best"
    if quality is QualityPreset.AUDIO:
        return "bestaudio/best"
    if quality is QualityPreset.CUSTOM:
        return validate_custom_format(custom_format)

    height = _HEIGHTS.get(quality)
    if height is None:
        raise InvalidQuality(f"Unknown quality preset: {quality!r}.")
    # End with a plain "best" fallback: generic sites (for example X/Twitter)
    # can omit height metadata entirely, which would otherwise make every
    # height-filtered selector match nothing.
    return f"bestvideo[height<={height}]+bestaudio/best[height<={height}]/best"


def validate_quality(quality: QualityPreset, custom_format: str | None = None) -> None:
    """Validate any extra input a preset needs. Selectors are built separately."""
    if quality is QualityPreset.CUSTOM:
        validate_custom_format(custom_format)


def parse_playlist_items(value: str | None) -> str | None:
    """Validate and canonicalize a ``playlist_items`` spec.

    Accepts ``1,3,5-7`` (spaces around tokens are tolerated) and returns the
    canonical comma-separated form. ``None`` and blank strings mean "all".
    """
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > MAX_PLAYLIST_ITEMS_LENGTH:
        raise InvalidPlaylistItems("That selection is too long.")

    normalized: list[str] = []
    total_selected = 0
    for raw_token in text.split(","):
        token = raw_token.strip()
        if not token:
            continue
        match = _PLAYLIST_TOKEN_RE.fullmatch(token)
        if match is None:
            raise InvalidPlaylistItems(
                "Use numbers and ranges, like 1,3,5-7.",
                hint="Selections are 1-based positions in the playlist.",
            )
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) is not None else start
        if start < 1 or end < 1 or end < start:
            raise InvalidPlaylistItems(
                "That selection range isn't valid.",
                hint="Use numbers and ranges, like 1,3,5-7.",
            )
        if end > MAX_PLAYLIST_INDEX:
            raise InvalidPlaylistItems("That playlist position is too large.")
        total_selected += end - start + 1
        if total_selected > MAX_PLAYLIST_SELECTION:
            raise InvalidPlaylistItems(
                f"Select at most {MAX_PLAYLIST_SELECTION} videos per download.",
                hint="Split very large playlists into smaller downloads.",
            )
        normalized.append(f"{start}-{end}" if start != end else str(start))

    if not normalized:
        return None
    return ",".join(normalized)


def _known_size(fmt: FormatInfo) -> int | None:
    if fmt.filesize is None or fmt.filesize <= 0:
        return None
    return fmt.filesize


def _best_video(fmts: list[FormatInfo], max_height: int | None = None) -> FormatInfo | None:
    videos = [
        fmt
        for fmt in fmts
        if (fmt.is_video_only or fmt.is_progressive)
        and (max_height is None or (fmt.height is not None and fmt.height <= max_height))
    ]
    if not videos:
        return None
    return max(videos, key=lambda fmt: (fmt.height or 0, _known_size(fmt) or 0))


def _best_audio(fmts: list[FormatInfo]) -> FormatInfo | None:
    audios = [fmt for fmt in fmts if fmt.is_audio_only]
    if not audios:
        return None
    return max(audios, key=lambda fmt: _known_size(fmt) or 0)


def _estimate(fmts: list[FormatInfo], max_height: int | None) -> int | None:
    video = _best_video(fmts, max_height)
    audio = _best_audio(fmts)
    if video is None:
        return None
    video_size = _known_size(video)
    audio_size = _known_size(audio) if audio is not None else None
    if video_size is None:
        return None
    if audio_size is None:
        return video_size
    return video_size + audio_size


def build_presets(fmts: tuple[FormatInfo, ...]) -> tuple[PresetInfo, ...]:
    """Return the fixed preset list, with best-effort size estimates."""
    formats = list(fmts)
    audio = _best_audio(formats)
    audio_size = _known_size(audio) if audio is not None else None
    return (
        PresetInfo(
            QualityPreset.BEST, label_for(QualityPreset.BEST), None, _estimate(formats, None)
        ),
        PresetInfo(
            QualityPreset.P1080,
            label_for(QualityPreset.P1080),
            1080,
            _estimate(formats, 1080),
        ),
        PresetInfo(
            QualityPreset.P720,
            label_for(QualityPreset.P720),
            720,
            _estimate(formats, 720),
        ),
        PresetInfo(
            QualityPreset.P480,
            label_for(QualityPreset.P480),
            480,
            _estimate(formats, 480),
        ),
        PresetInfo(QualityPreset.AUDIO, label_for(QualityPreset.AUDIO), None, audio_size),
        PresetInfo(QualityPreset.CUSTOM, label_for(QualityPreset.CUSTOM), None, None),
    )
