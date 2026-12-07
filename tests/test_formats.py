from __future__ import annotations

import pytest

from stow.domain.enums import QualityPreset
from stow.domain.errors import InvalidPlaylistItems, InvalidQuality
from stow.domain.formats import (
    build_presets,
    is_audio,
    parse_playlist_items,
    selector_for,
    validate_custom_format,
    validate_quality,
)
from stow.domain.models import FormatInfo


@pytest.mark.parametrize(
    ("quality", "selector"),
    [
        (QualityPreset.BEST, "bestvideo+bestaudio/best"),
        (
            QualityPreset.P1080,
            "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
        ),
        (
            QualityPreset.P720,
            "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
        ),
        (
            QualityPreset.P480,
            "bestvideo[height<=480]+bestaudio/best[height<=480]/best",
        ),
        (QualityPreset.AUDIO, "bestaudio/best"),
    ],
)
def test_selector_for_presets(quality: QualityPreset, selector: str) -> None:
    assert selector_for(quality) == selector


def test_selector_for_custom_returns_selector() -> None:
    assert selector_for(QualityPreset.CUSTOM, " 137+140 ") == "137+140"


def test_custom_format_accepts_realistic_selectors() -> None:
    for selector in (
        "137+140",
        "bv*[height<=1080]+ba/b",
        "bestvideo[ext=mp4][vcodec^=avc1]/best[ext=mp4]",
        "298+299",
    ):
        assert validate_custom_format(selector) == selector


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "   ",
        "-f 137",
        "137; rm -rf /",
        "137\n140",
        "137 140",
        "best'",
        "a" * 201,
    ],
)
def test_custom_format_rejects_bad_values(value: str | None) -> None:
    with pytest.raises(InvalidQuality):
        validate_custom_format(value)


def test_validate_quality_only_requires_custom_input_for_custom() -> None:
    validate_quality(QualityPreset.BEST)
    validate_quality(QualityPreset.P1080)
    validate_quality(QualityPreset.CUSTOM, "137+140")
    with pytest.raises(InvalidQuality):
        validate_quality(QualityPreset.CUSTOM, None)


def test_is_audio() -> None:
    assert is_audio(QualityPreset.AUDIO)
    assert not is_audio(QualityPreset.BEST)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("1", "1"),
        ("1,3,5-7", "1,3,5-7"),
        (" 1 , 3 , 5 - 7 ", "1,3,5-7"),
        ("1,2,2,3", "1,2,2,3"),
        ("1,,2", "1,2"),
        ("4-4", "4"),
        ("1-2,3-4", "1-2,3-4"),
        ("1-500", "1-500"),
    ],
)
def test_parse_playlist_items(value: str | None, expected: str | None) -> None:
    assert parse_playlist_items(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "0",
        "5-3",
        "a",
        "1,a",
        "1-",
        "-2",
        "10001",
        "1-" + "0" * 10,
        "1-501",
        ",".join(["10000"] * 400),
    ],
)
def test_parse_playlist_items_rejects_bad_values(value: str) -> None:
    with pytest.raises(InvalidPlaylistItems):
        parse_playlist_items(value)


def _format(
    fmt_id: str,
    height: int | None,
    *,
    video: str | None = "avc1",
    audio: str | None = "none",
    size: int | None = None,
) -> FormatInfo:
    return FormatInfo(
        id=fmt_id,
        ext="mp4",
        height=height,
        vcodec=video,
        acodec=audio,
        filesize=size,
    )


def test_build_presets_estimates_video_plus_audio() -> None:
    formats = (
        _format("137", 1080, size=100),
        _format("136", 720, size=50),
        _format("135", 480, size=25),
        _format("140", None, video="none", audio="mp4a", size=10),
    )
    presets = {preset.id: preset for preset in build_presets(formats)}
    assert presets[QualityPreset.BEST].filesize == 110
    assert presets[QualityPreset.P1080].filesize == 110
    assert presets[QualityPreset.P720].filesize == 60
    assert presets[QualityPreset.P480].filesize == 35
    assert presets[QualityPreset.AUDIO].filesize == 10
    assert presets[QualityPreset.CUSTOM].filesize is None
    assert [preset.id for preset in build_presets(formats)] == [
        QualityPreset.BEST,
        QualityPreset.P1080,
        QualityPreset.P720,
        QualityPreset.P480,
        QualityPreset.AUDIO,
        QualityPreset.CUSTOM,
    ]


def test_build_presets_unknown_sizes_are_none() -> None:
    formats = (_format("137", 1080, size=None), _format("140", None, video="none", audio="a"))
    presets = {preset.id: preset for preset in build_presets(formats)}
    assert presets[QualityPreset.BEST].filesize is None
    assert presets[QualityPreset.P1080].filesize is None


def test_build_presets_with_no_video_formats() -> None:
    formats = (_format("140", None, video="none", audio="a", size=10),)
    presets = {preset.id: preset for preset in build_presets(formats)}
    assert presets[QualityPreset.BEST].filesize is None


def test_build_presets_handles_unknown_codecs_and_audio_resolution() -> None:
    # X/Twitter exposes progressive HTTP formats without codec fields and HLS
    # audio tracks whose resolution is "audio only".
    formats = (
        FormatInfo(
            id="http-2176",
            ext="mp4",
            resolution="720x1280",
            height=1280,
            filesize=100,
        ),
        FormatInfo(
            id="http-950",
            ext="mp4",
            resolution="480x852",
            height=852,
            filesize=50,
        ),
        FormatInfo(
            id="hls-audio-128000-Audio",
            ext="mp4",
            resolution="audio only",
            filesize=10,
        ),
    )
    presets = {preset.id: preset for preset in build_presets(formats)}
    assert presets[QualityPreset.BEST].filesize == 110
    assert presets[QualityPreset.P1080].filesize == 60
    assert presets[QualityPreset.AUDIO].filesize == 10
