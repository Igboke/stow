from __future__ import annotations

import pytest

from stow.domain.enums import ResolveMode, UrlKind
from stow.domain.errors import InvalidUrl
from stow.domain.urls import ParsedUrl, apply_mode, classify_url

VIDEO_ID = "dQw4w9WgXcQ"
OTHER_ID = "abcDEF12345"
PLAYLIST_ID = "PLabcdefghijklmnopqrstuvwxyz012345"


@pytest.mark.parametrize(
    ("raw", "kind"),
    [
        (f"https://www.youtube.com/watch?v={VIDEO_ID}", UrlKind.VIDEO),
        (f"https://youtube.com/watch?v={VIDEO_ID}", UrlKind.VIDEO),
        (f"http://www.youtube.com/watch?v={VIDEO_ID}", UrlKind.VIDEO),
        (f"https://youtu.be/{VIDEO_ID}", UrlKind.VIDEO),
        (f"https://www.youtu.be/{VIDEO_ID}", UrlKind.VIDEO),
        (f"https://youtu.be/{VIDEO_ID}?t=42", UrlKind.VIDEO),
        (f"https://m.youtube.com/watch?v={VIDEO_ID}", UrlKind.VIDEO),
        (f"https://music.youtube.com/watch?v={VIDEO_ID}", UrlKind.VIDEO),
        (f"https://www.youtube.com/shorts/{VIDEO_ID}", UrlKind.VIDEO),
        (f"https://www.youtube.com/embed/{VIDEO_ID}", UrlKind.VIDEO),
        (f"https://www.youtube.com/live/{VIDEO_ID}", UrlKind.VIDEO),
        (f"https://www.youtube-nocookie.com/embed/{VIDEO_ID}", UrlKind.VIDEO),
        (f"https://www.youtube.com/playlist?list={PLAYLIST_ID}", UrlKind.PLAYLIST),
        (
            f"https://www.youtube.com/watch?v={VIDEO_ID}&list={PLAYLIST_ID}",
            UrlKind.AMBIGUOUS,
        ),
        (
            f"https://www.youtube.com/watch?list={PLAYLIST_ID}&v={VIDEO_ID}",
            UrlKind.AMBIGUOUS,
        ),
        (f"https://www.youtube.com/watch?list={PLAYLIST_ID}", UrlKind.PLAYLIST),
        (f"https://www.youtube.com/watch?v={VIDEO_ID}#t=10", UrlKind.VIDEO),
        (f"  https://youtu.be/{VIDEO_ID}  ", UrlKind.VIDEO),
        (f"HTTPS://WWW.YOUTUBE.COM/watch?v={VIDEO_ID}", UrlKind.VIDEO),
        (f"https://www.youtube.com./watch?v={VIDEO_ID}", UrlKind.VIDEO),
    ],
)
def test_classifies_supported_urls(raw: str, kind: UrlKind) -> None:
    parsed = classify_url(raw)
    assert parsed.kind is kind


def test_canonicalizes_share_link() -> None:
    parsed = classify_url(f"https://youtu.be/{VIDEO_ID}?t=42")
    assert parsed.url == f"https://www.youtube.com/watch?v={VIDEO_ID}"
    assert parsed.video_id == VIDEO_ID
    assert parsed.playlist_id is None


def test_canonicalizes_ambiguous_url() -> None:
    parsed = classify_url(f"https://youtu.be/{VIDEO_ID}?list={PLAYLIST_ID}")
    assert parsed.kind is UrlKind.AMBIGUOUS
    assert parsed.video_id == VIDEO_ID
    assert parsed.playlist_id == PLAYLIST_ID
    assert parsed.url == f"https://www.youtube.com/watch?v={VIDEO_ID}&list={PLAYLIST_ID}"


def test_canonicalizes_shorts_to_watch_url() -> None:
    parsed = classify_url(f"https://www.youtube.com/shorts/{VIDEO_ID}?feature=share")
    assert parsed.url == f"https://www.youtube.com/watch?v={VIDEO_ID}"


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "not a url",
        "youtube.com/watch?v=abc",
        f"ftp://youtube.com/watch?v={VIDEO_ID}",
        f"file:///tmp/{VIDEO_ID}",
        f"javascript:alert('{VIDEO_ID}')",
        f"https://youtube.com@evil.com/watch?v={VIDEO_ID}",
        f"https://youtube.com.evil.com/watch?v={VIDEO_ID}",
        f"https://evil.youtube.com/watch?v={VIDEO_ID}",
        f"https://127.0.0.1/watch?v={VIDEO_ID}",
        f"https://[::1]/watch?v={VIDEO_ID}",
        f"https://www.youtube.com:8443/watch?v={VIDEO_ID}",
        f"https://www.youtube.com:80/watch?v={VIDEO_ID}",
        f"https://www.youtube.com/watch?v={VIDEO_ID} extra",
        "https://www.youtube.com/watch",
        "https://www.youtube.com/watch?v=",
        "https://www.youtube.com/watch?v=bad id",
        "https://www.youtube.com/playlist",
        "https://www.youtube.com/playlist?list=",
        "https://www.youtube.com/channel/UC123",
        f"https://www.youtube.com/watch?v={'a' * 65}",
        "https://www.youtube.com././watch?v=abc",
    ],
)
def test_rejects_invalid_urls(raw: str) -> None:
    with pytest.raises(InvalidUrl):
        classify_url(raw)


def test_rejects_non_string() -> None:
    with pytest.raises(InvalidUrl):
        classify_url(None)  # type: ignore[arg-type]


def test_rejects_unicode_host_lookalike() -> None:
    with pytest.raises(InvalidUrl):
        classify_url(f"https://www.y\u043eutube.com/watch?v={VIDEO_ID}")


def test_rejects_url_over_limit() -> None:
    with pytest.raises(InvalidUrl):
        classify_url("https://youtu.be/" + "a" * 3000)


def test_apply_auto_keeps_kind() -> None:
    parsed = classify_url(f"https://youtu.be/{VIDEO_ID}")
    assert apply_mode(parsed, ResolveMode.AUTO) == parsed


def test_apply_video_mode_strips_playlist() -> None:
    parsed = classify_url(f"https://www.youtube.com/watch?v={VIDEO_ID}&list={PLAYLIST_ID}")
    video = apply_mode(parsed, ResolveMode.VIDEO)
    assert video.kind is UrlKind.VIDEO
    assert video.url == f"https://www.youtube.com/watch?v={VIDEO_ID}"
    assert video.playlist_id is None
    assert video.video_id == VIDEO_ID


def test_apply_playlist_mode_strips_video() -> None:
    parsed = classify_url(f"https://www.youtube.com/watch?v={VIDEO_ID}&list={PLAYLIST_ID}")
    playlist = apply_mode(parsed, ResolveMode.PLAYLIST)
    assert playlist.kind is UrlKind.PLAYLIST
    assert playlist.url == f"https://www.youtube.com/playlist?list={PLAYLIST_ID}"
    assert playlist.video_id is None


def test_apply_video_mode_rejects_pure_playlist() -> None:
    parsed = classify_url(f"https://www.youtube.com/playlist?list={PLAYLIST_ID}")
    with pytest.raises(InvalidUrl):
        apply_mode(parsed, ResolveMode.VIDEO)


def test_apply_playlist_mode_rejects_pure_video() -> None:
    parsed = classify_url(f"https://youtu.be/{VIDEO_ID}")
    with pytest.raises(InvalidUrl):
        apply_mode(parsed, ResolveMode.PLAYLIST)


def test_parsed_url_predicates() -> None:
    video = ParsedUrl(UrlKind.VIDEO, "u", video_id=VIDEO_ID)
    playlist = ParsedUrl(UrlKind.PLAYLIST, "u", playlist_id=PLAYLIST_ID)
    ambiguous = ParsedUrl(UrlKind.AMBIGUOUS, "u", video_id=VIDEO_ID, playlist_id=PLAYLIST_ID)
    assert video.is_video
    assert not video.is_playlist
    assert playlist.is_playlist
    assert ambiguous.is_video is False
    assert ambiguous.is_playlist is False


def public_host(_host: str) -> tuple[str, ...]:
    return ("93.184.216.34",)


def test_generic_urls_require_the_opt_in() -> None:
    with pytest.raises(InvalidUrl):
        classify_url("https://vimeo.com/12345")


def test_generic_urls_are_accepted_when_enabled() -> None:
    parsed = classify_url(
        "https://Vimeo.com/12345?share=copy#t=10",
        allow_any_url=True,
        resolver=public_host,
    )
    assert parsed.kind is UrlKind.UNKNOWN
    assert parsed.url == "https://vimeo.com/12345?share=copy"
    assert parsed.video_id is None
    assert parsed.playlist_id is None


def test_generic_urls_allow_http_and_standard_ports() -> None:
    parsed = classify_url(
        "http://example.com:80/watch?id=1",
        allow_any_url=True,
        resolver=public_host,
    )
    assert parsed.url == "http://example.com/watch?id=1"


def test_generic_x_links_drop_share_tracking_params() -> None:
    parsed = classify_url(
        "https://x.com/example/status/123?a=abc&s=20#fragment",
        allow_any_url=True,
        resolver=public_host,
    )
    assert parsed.url == "https://x.com/example/status/123"


def test_generic_non_x_links_keep_query_params() -> None:
    parsed = classify_url(
        "https://vimeo.com/12345?share=copy",
        allow_any_url=True,
        resolver=public_host,
    )
    assert parsed.url == "https://vimeo.com/12345?share=copy"


@pytest.mark.parametrize(
    "raw",
    [
        "https://127.0.0.1/video",
        "https://[::1]/video",
        "https://169.254.169.254/latest/meta-data",
        "https://localhost/video",
        "https://printer.local/video",
        "https://intranet/video",
        "https://example.com:8443/video",
        "https://user:pass@example.com/video",
        "file:///tmp/video.mp4",
    ],
)
def test_generic_urls_reject_local_or_unsafe_targets(raw: str) -> None:
    with pytest.raises(InvalidUrl):
        classify_url(raw, allow_any_url=True, resolver=public_host)


def test_generic_urls_reject_private_dns_results() -> None:
    with pytest.raises(InvalidUrl):
        classify_url(
            "https://example.com/video",
            allow_any_url=True,
            resolver=lambda _host: ("10.0.0.5",),
        )


def test_generic_urls_reject_unresolvable_hosts() -> None:
    def offline(_host: str) -> tuple[str, ...]:
        raise OSError("offline")

    with pytest.raises(InvalidUrl):
        classify_url("https://example.com/video", allow_any_url=True, resolver=offline)


def test_apply_mode_marks_unknown_kind() -> None:
    parsed = classify_url("https://vimeo.com/12345", allow_any_url=True, resolver=public_host)
    assert apply_mode(parsed, ResolveMode.AUTO).kind is UrlKind.UNKNOWN
    assert apply_mode(parsed, ResolveMode.VIDEO).kind is UrlKind.VIDEO
    assert apply_mode(parsed, ResolveMode.PLAYLIST).kind is UrlKind.PLAYLIST
