from __future__ import annotations

import ipaddress
import re
import socket
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import NoReturn
from urllib.parse import parse_qs, urlsplit, urlunsplit

from stow.domain.enums import ResolveMode, UrlKind
from stow.domain.errors import InvalidUrl

MAX_URL_LENGTH = 2048
HostResolver = Callable[[str], tuple[str, ...]]

# Only these hosts are accepted. Subdomains are not matched implicitly; add
# each supported host explicitly so a lookalike domain cannot slip through.
ALLOWED_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
        "www.youtu.be",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com",
    }
)

_VIDEO_PATH_PREFIXES = ("/shorts/", "/embed/", "/live/", "/v/")
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_LIST_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_SCHEMES = frozenset({"http", "https"})
_LOCAL_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".home.arpa",
    ".lan",
)
# X/Twitter share links carry tracking parameters that do not affect the
# status page. Drop them so logs, archives, and job rows stay readable.
_QUERYLESS_HOSTS = frozenset(
    {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"}
)
_GENERIC_FAIL = "That link isn't a supported video page."
_GENERIC_HINT = "Paste a link to a video or playlist on a supported site."


@dataclass(frozen=True, slots=True)
class ParsedUrl:
    """A validated YouTube URL plus the identifiers it contains."""

    kind: UrlKind
    url: str
    video_id: str | None = None
    playlist_id: str | None = None

    @property
    def is_video(self) -> bool:
        return self.kind is UrlKind.VIDEO

    @property
    def is_playlist(self) -> bool:
        return self.kind is UrlKind.PLAYLIST

    @property
    def is_ambiguous(self) -> bool:
        return self.kind is UrlKind.AMBIGUOUS


def _fail(message: str, hint: str = "Paste a watch, share, or playlist link.") -> NoReturn:
    raise InvalidUrl(message, hint=hint)


def _fail_generic(message: str = _GENERIC_FAIL) -> NoReturn:
    raise InvalidUrl(message, hint=_GENERIC_HINT)


def _resolve_host(host: str) -> tuple[str, ...]:
    """Resolve a hostname so generic URLs cannot target private networks."""
    infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return tuple(str(info[4][0]) for info in infos)


def _is_public_address(value: str) -> bool:
    address = value.split("%", 1)[0]
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    return parsed.is_global


def _guard_generic_host(host: str, resolver: HostResolver) -> None:
    """Best-effort SSRF guard for the opt-in non-YouTube path.

    DNS is resolved before handing the URL to yt-dlp. This blocks loopback,
    private, link-local, and metadata addresses, but it cannot fully prevent
    DNS rebinding. Generic URLs remain an explicit, trusted-network opt-in.
    """
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        _fail_generic("Use a website name instead of an IP address.")

    if (
        host in {"localhost", "localhost.localdomain"}
        or host.endswith(_LOCAL_SUFFIXES)
        or "." not in host
    ):
        _fail_generic("That link points to a local address.")

    try:
        addresses = resolver(host)
    except OSError:
        _fail_generic("That site couldn't be found.")

    if not addresses or any(not _is_public_address(address) for address in addresses):
        _fail_generic("That link points to a private or reserved address.")


def _clean_host(raw_host: str, *, generic: bool = False) -> str:
    """Return a canonical ASCII host or reject it.

    NFKC plus the ASCII check rejects Unicode lookalikes. A trailing dot is
    legal in DNS but would not match the allowlist, so strip it explicitly.
    """
    host = unicodedata.normalize("NFKC", raw_host).strip().rstrip(".").lower()
    if not host:
        if generic:
            _fail_generic("That link doesn't include a website.")
        _fail("That link doesn't include a website.")
    try:
        host.encode("ascii")
    except UnicodeEncodeError:
        if generic:
            _fail_generic("That link uses a website name Stow doesn't support.")
        _fail("That link isn't a YouTube video or playlist.")
    return host


def _validate_id(value: str, pattern: re.Pattern[str], label: str) -> str:
    if not pattern.fullmatch(value):
        _fail(f"That link has an invalid {label}.")
    return value


def _extract_path_id(path: str, prefix: str) -> str | None:
    if not path.startswith(prefix):
        return None
    remainder = path[len(prefix) :].strip("/")
    if not remainder:
        return None
    return _validate_id(remainder.split("/", 1)[0], _ID_RE, "video ID")


def _query_value(query: dict[str, list[str]], key: str) -> str | None:
    values = query.get(key)
    if not values:
        return None
    value = values[0].strip()
    return value or None


def _watch_url(video_id: str) -> str:
    return urlunsplit(("https", "www.youtube.com", "/watch", f"v={video_id}", ""))


def _playlist_url(playlist_id: str) -> str:
    return urlunsplit(("https", "www.youtube.com", "/playlist", f"list={playlist_id}", ""))


def _ambiguous_url(video_id: str, playlist_id: str) -> str:
    return urlunsplit(
        ("https", "www.youtube.com", "/watch", f"v={video_id}&list={playlist_id}", "")
    )


def _classify_youtube(
    host: str,
    path: str,
    query: dict[str, list[str]],
) -> ParsedUrl:
    if host in {"youtu.be", "www.youtu.be"}:
        video_id = path.strip("/")
        if not video_id or "/" in video_id:
            _fail("That share link is missing its video ID.")
        video_id = _validate_id(video_id, _ID_RE, "video ID")
        playlist_id = _query_value(query, "list")
        if playlist_id is not None:
            playlist_id = _validate_id(playlist_id, _LIST_RE, "playlist ID")
            return ParsedUrl(
                UrlKind.AMBIGUOUS,
                _ambiguous_url(video_id, playlist_id),
                video_id=video_id,
                playlist_id=playlist_id,
            )
        return ParsedUrl(UrlKind.VIDEO, _watch_url(video_id), video_id=video_id)

    if path in {"/watch", "/watch/"}:
        vid = _query_value(query, "v")
        plist = _query_value(query, "list")
        if vid is not None:
            vid = _validate_id(vid, _ID_RE, "video ID")
        if plist is not None:
            plist = _validate_id(plist, _LIST_RE, "playlist ID")

        if vid and plist:
            return ParsedUrl(
                UrlKind.AMBIGUOUS,
                _ambiguous_url(vid, plist),
                video_id=vid,
                playlist_id=plist,
            )
        if vid:
            return ParsedUrl(UrlKind.VIDEO, _watch_url(vid), video_id=vid)
        if plist:
            return ParsedUrl(
                UrlKind.PLAYLIST,
                _playlist_url(plist),
                playlist_id=plist,
            )
        _fail("That watch link is missing its video ID.")

    if path in {"/playlist", "/playlist/"}:
        plist_id = _query_value(query, "list")
        if plist_id is None:
            _fail("That playlist link is missing its playlist ID.")
        plist_id = _validate_id(plist_id, _LIST_RE, "playlist ID")
        return ParsedUrl(
            UrlKind.PLAYLIST,
            _playlist_url(plist_id),
            playlist_id=plist_id,
        )

    for prefix in _VIDEO_PATH_PREFIXES:
        path_vid = _extract_path_id(path, prefix)
        if path_vid is not None:
            return ParsedUrl(UrlKind.VIDEO, _watch_url(path_vid), video_id=path_vid)

    # A channel or homepage URL that happens to carry a list parameter is not
    # a playlist we understand; require the canonical /playlist form.
    _fail("That link isn't a YouTube video or playlist.")


def classify_url(
    raw: object,
    *,
    allow_any_url: bool = False,
    resolver: HostResolver | None = None,
) -> ParsedUrl:
    """Validate and canonicalize a pasted URL.

    YouTube links are canonicalized into their watch/playlist forms. When
    ``allow_any_url`` is enabled, other public HTTP(S) URLs are accepted as
    ``UrlKind.UNKNOWN`` so the engine can decide whether they are a video or a
    playlist. Raises ``InvalidUrl`` with a user-safe message otherwise.
    """
    if not isinstance(raw, str):
        if allow_any_url:
            _fail_generic("Paste a link as text.")
        _fail("Paste a YouTube link as text.")

    text = raw.strip()
    if not text:
        if allow_any_url:
            _fail_generic("Paste a link first.")
        _fail("Paste a YouTube link first.")
    if len(text) > MAX_URL_LENGTH:
        _fail("That link is too long.", hint="Try copying the share link again.")
    if any(ch.isspace() for ch in text):
        _fail("That link contains spaces.", hint="Copy the link without extra text.")

    parts = urlsplit(text)
    scheme = parts.scheme.lower()
    if scheme not in _SCHEMES:
        if allow_any_url:
            _fail_generic("Use an http:// or https:// link.")
        _fail("That link isn't a YouTube video or playlist.")

    try:
        port = parts.port
        raw_host = parts.hostname or ""
    except ValueError:
        _fail("That link has an invalid port or host.")

    if parts.username or parts.password:
        if allow_any_url:
            _fail_generic("Links with a username or password aren't supported.")
        _fail("That link isn't a YouTube video or playlist.")

    default_port = 80 if scheme == "http" else 443
    if port is not None and port != default_port:
        _fail("That link uses an unsupported port.", hint="Use a normal web address.")

    host = _clean_host(raw_host, generic=allow_any_url)
    path = parts.path or "/"
    query = parse_qs(parts.query, keep_blank_values=False)

    if host in ALLOWED_HOSTS:
        return _classify_youtube(host, path, query)

    if not allow_any_url:
        _fail("That link isn't a YouTube video or playlist.")

    _guard_generic_host(host, resolver or _resolve_host)
    query_string = "" if host in _QUERYLESS_HOSTS else parts.query
    normalized = urlunsplit((scheme, host, path, query_string, ""))
    return ParsedUrl(UrlKind.UNKNOWN, normalized)


def apply_mode(parsed: ParsedUrl, mode: ResolveMode) -> ParsedUrl:
    """Reconcile a caller's requested mode with what the URL actually is."""
    if mode is ResolveMode.AUTO:
        return parsed

    if parsed.kind is UrlKind.UNKNOWN:
        return replace(
            parsed,
            kind=UrlKind.VIDEO if mode is ResolveMode.VIDEO else UrlKind.PLAYLIST,
        )

    if mode is ResolveMode.VIDEO:
        if parsed.kind not in {UrlKind.VIDEO, UrlKind.AMBIGUOUS}:
            _fail("That link is a playlist, not a video.")
        assert parsed.video_id is not None
        return replace(
            parsed,
            kind=UrlKind.VIDEO,
            url=_watch_url(parsed.video_id),
            playlist_id=None,
        )

    if parsed.kind not in {UrlKind.PLAYLIST, UrlKind.AMBIGUOUS}:
        _fail("That link is a video, not a playlist.")
    assert parsed.playlist_id is not None
    return replace(
        parsed,
        kind=UrlKind.PLAYLIST,
        url=_playlist_url(parsed.playlist_id),
        video_id=None,
    )
