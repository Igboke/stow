from __future__ import annotations

import contextlib
import hmac
import ipaddress
import os
import secrets
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, cast
from urllib.parse import quote, urlsplit

import segno
from flask import (
    Blueprint,
    Response,
    current_app,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
)
from flask.typing import ResponseReturnValue

from stow.config import Config, is_loopback, normalize_public_host
from stow.domain.errors import ConfigError, PairingUnavailable

COOKIE_NAME = "stow_token"
COOKIE_MAX_AGE = 365 * 24 * 60 * 60
PAIRING_TTL_SECONDS = 10 * 60

_LAN_NETWORKS = (
    ipaddress.IPv4Network("192.168.0.0/16"),
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("100.64.0.0/10"),
)
_VIRTUAL_NETWORKS = (
    ipaddress.IPv4Network("172.17.0.0/16"),
    ipaddress.IPv4Network("10.0.2.0/24"),
)


@dataclass(frozen=True, slots=True)
class PairingCode:
    value: str
    expires_at: float


class PhoneAccessController(Protocol):
    """Implemented by the desktop supervisor, not by ``stow serve``."""

    last_error: str | None

    def enable(self) -> Config: ...

    def disable(self) -> Config: ...


class PairingManager:
    """Short-lived, single-use codes that a phone can exchange for a cookie."""

    def __init__(
        self,
        *,
        ttl_seconds: float = PAIRING_TTL_SECONDS,
        clock: Callable[[], float] = time.time,
        code_factory: Callable[[], str] = lambda: secrets.token_urlsafe(18),
    ) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._code_factory = code_factory
        self._lock = threading.Lock()
        self._code: PairingCode | None = None

    def current(self) -> PairingCode:
        with self._lock:
            return self._ensure_locked()

    def rotate(self) -> PairingCode:
        with self._lock:
            self._code = self._new_locked()
            return self._code

    def redeem(self, value: str) -> bool:
        with self._lock:
            current = self._ensure_locked()
            if not hmac.compare_digest(value.encode("utf-8"), current.value.encode("utf-8")):
                return False
            self._code = None
            return True

    def remaining(self) -> int:
        with self._lock:
            code = self._ensure_locked()
            return max(0, int(code.expires_at - self._clock()))

    def _new_locked(self) -> PairingCode:
        return PairingCode(
            value=self._code_factory(),
            expires_at=self._clock() + self._ttl,
        )

    def _ensure_locked(self) -> PairingCode:
        if self._code is None or self._code.expires_at <= self._clock():
            self._code = self._new_locked()
        return self._code


def _request_host() -> str | None:
    try:
        return urlsplit(request.host_url).hostname
    except ValueError:
        return None


def _default_route_address() -> str | None:
    """Ask the OS which local address it would use for an outside route.

    A UDP connect only selects a route; it does not send a packet.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("1.1.1.1", 80))
            return str(sock.getsockname()[0])
    except OSError:
        return None


def _hostname_addresses() -> list[str]:
    try:
        hostname = socket.gethostname()
    except OSError:
        return []
    found: list[str] = []
    try:
        for item in socket.getaddrinfo(hostname, None, socket.AF_INET, socket.SOCK_STREAM):
            found.append(str(item[4][0]))
    except OSError:
        pass
    with contextlib.suppress(OSError):
        found.extend(str(value) for value in socket.gethostbyname_ex(hostname)[2])
    return found


def _is_lan_address(address: ipaddress.IPv4Address) -> bool:
    if address.is_loopback or address.is_link_local or address.is_unspecified:
        return False
    if address.is_multicast:
        return False
    if any(address in network for network in _VIRTUAL_NETWORKS):
        return False
    return any(address in network for network in _LAN_NETWORKS)


def _rank(address: ipaddress.IPv4Address) -> tuple[int, int, str]:
    virtual = any(address in network for network in _VIRTUAL_NETWORKS)
    if address in _LAN_NETWORKS[0]:
        family = 0
    elif address in _LAN_NETWORKS[1]:
        family = 1
    elif address in _LAN_NETWORKS[2]:
        family = 2
    else:
        family = 3
    return (1 if virtual else 0, family, str(address))


def detect_lan_addresses() -> list[str]:
    """Return likely phone-reachable IPv4 addresses, best first.

    Interface enumeration is intentionally heuristic: the standard library
    gives us the default route and hostname records, not adapter names. The
    pairing screen lets the user pick another address or set
    ``STOW_PUBLIC_HOST`` when a VPN or container adapter wins.
    """
    raw = [address for address in (_default_route_address(),) if address]
    raw.extend(_hostname_addresses())
    addresses: dict[str, ipaddress.IPv4Address] = {}
    for value in raw:
        try:
            address = ipaddress.IPv4Address(value)
        except ipaddress.AddressValueError:
            continue
        if _is_lan_address(address):
            addresses[str(address)] = address
    return [str(address) for address in sorted(addresses.values(), key=_rank)]


def _valid_host(value: str | None) -> str | None:
    try:
        return normalize_public_host(value)
    except ConfigError:
        return None


def pairing_candidates(config: Config, request_host: str | None = None) -> list[str]:
    found: list[str] = []
    if config.public_host:
        found.append(config.public_host)
    if not is_loopback(config.host) and config.host not in {"0.0.0.0", "::"}:  # noqa: S104
        found.append(config.host)
    if (
        request_host and not is_loopback(request_host) and request_host not in {"0.0.0.0", "::"}  # noqa: S104
    ):
        found.append(request_host)
    found.extend(detect_lan_addresses())
    unique: list[str] = []
    for value in found:
        normalized = _valid_host(value)
        if normalized and normalized not in unique:
            unique.append(normalized)
    return unique


def choose_host(config: Config, candidates: list[str], requested: str | None) -> str | None:
    normalized = _valid_host(requested)
    if normalized:
        return normalized
    if config.public_host:
        return config.public_host
    return candidates[0] if candidates else None


def pair_url(host: str, port: int, code: str) -> str:
    return f"http://{host}:{port}/pair/{quote(code, safe='')}"


def qr_data_uri(url: str) -> str:
    code = segno.make(url, error="m", micro=False)
    return str(code.svg_data_uri(scale=6, border=2, dark="#161a17", light="#ffffff", xmldecl=False))


def is_container() -> bool:
    return Path("/.dockerenv").exists() or os.environ.get("STOW_CONTAINER") == "1"


def is_wsl() -> bool:
    """True when running inside the Windows Subsystem for Linux."""
    for path in (Path("/proc/sys/kernel/osrelease"), Path("/proc/version")):
        try:
            if "microsoft" in path.read_text(encoding="utf-8", errors="ignore").lower():
                return True
        except OSError:
            continue
    return False


WSL_WARNING = (
    "Stow is running inside WSL. This address is on the WSL virtual network, so "
    "phones usually can't reach it. Run Stow on Windows, enable WSL mirrored "
    "networking, or forward port 8080 and set STOW_PUBLIC_HOST to the Windows "
    "Wi-Fi address."
)


def set_auth_cookie(response: Response, token: str, *, secure: bool) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="Lax",
        secure=secure,
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/", samesite="Lax")


def _config() -> Config:
    return cast(Config, current_app.extensions["stow_config"])


def _manager() -> PairingManager:
    return cast(PairingManager, current_app.extensions["stow_pairing"])


def _controller() -> PhoneAccessController | None:
    return cast(PhoneAccessController | None, current_app.extensions.get("stow_phone_access"))


def _remote_is_loopback() -> bool:
    remote = request.remote_addr
    return True if remote is None else is_loopback(remote)


def _status_payload(requested_host: str | None = None) -> dict[str, object]:
    config = _config()
    manager = _manager()
    code = manager.current()
    candidates = pairing_candidates(config, _request_host())
    selected = choose_host(config, candidates, requested_host)
    controller = _controller()

    enabled = not is_loopback(config.host) and config.token is not None
    if config.token is None:
        reason = "token_required"
    elif not enabled:
        reason = "phone_access_off"
    else:
        reason = None

    error = controller.last_error if controller is not None else None
    warning = WSL_WARNING if is_wsl() and not config.public_host else None
    url: str | None = None
    qr: str | None = None
    if enabled and selected:
        url = pair_url(selected, config.port, code.value)
        qr = qr_data_uri(url)
    elif enabled and not selected:
        error = error or (
            "Stow couldn't find a network address. Set STOW_PUBLIC_HOST to the "
            "computer's Wi-Fi address."
        )

    return {
        "enabled": enabled,
        "managed": controller is not None,
        "reason": reason,
        "host": selected,
        "port": config.port,
        "candidates": candidates,
        "url": url,
        "qr": qr,
        "expires_at": datetime.fromtimestamp(code.expires_at, UTC).isoformat(),
        "expires_in": manager.remaining(),
        "phone": not _remote_is_loopback(),
        "this_device": bool(request.cookies.get(COOKIE_NAME)),
        "container": is_container(),
        "error": error,
        "warning": warning,
    }


def _no_store(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    return response


api_bp = Blueprint("pairing_api", __name__, url_prefix="/api/pairing")
page_bp = Blueprint("pairing_page", __name__)


@api_bp.get("", strict_slashes=False)
def pairing_status() -> Response:
    response = jsonify(_status_payload(request.args.get("host")))
    return _no_store(response)


@api_bp.post("/code")
def new_code() -> Response:
    _manager().rotate()
    response = jsonify(_status_payload(request.args.get("host")))
    _no_store(response)
    response.status_code = 202
    return response


@api_bp.post("/enable")
def enable() -> Response:
    if not _remote_is_loopback():
        raise PairingUnavailable(hint="Change phone access from the computer running Stow.")
    controller = _controller()
    if controller is None:
        raise PairingUnavailable(
            hint="Restart Stow with LAN phone access, or set STOW_HOST and STOW_TOKEN."
        )
    controller.enable()
    config = _config()
    response = jsonify(_status_payload())
    response.status_code = 202
    _no_store(response)
    if config.token:
        set_auth_cookie(response, config.token, secure=request.is_secure)
    return response


@api_bp.post("/disable")
def disable() -> Response:
    if not _remote_is_loopback():
        raise PairingUnavailable(hint="Change phone access from the computer running Stow.")
    controller = _controller()
    if controller is None:
        raise PairingUnavailable(hint="Phone access is controlled by STOW_HOST and STOW_TOKEN.")
    controller.disable()
    config = _config()
    response = jsonify(_status_payload())
    response.status_code = 202
    _no_store(response)
    if config.token:
        set_auth_cookie(response, config.token, secure=request.is_secure)
    else:
        clear_auth_cookie(response)
    return response


@api_bp.post("/disconnect")
def disconnect() -> Response:
    response = Response(status=204)
    clear_auth_cookie(response)
    return _no_store(response)


@page_bp.get("/pair/<code>")
def redeem(code: str) -> ResponseReturnValue:
    config = _config()
    if config.token is None or is_loopback(config.host):
        response = make_response(render_template("pair.html", paired=False, reason="off"))
        return _no_store(response), 410
    if not _manager().redeem(code):
        response = make_response(render_template("pair.html", paired=False, reason="expired"))
        return _no_store(response), 410
    response = make_response(redirect("/", code=303))
    set_auth_cookie(response, config.token, secure=request.is_secure)
    return _no_store(response)


__all__ = [
    "COOKIE_NAME",
    "WSL_WARNING",
    "PairingCode",
    "PairingManager",
    "PhoneAccessController",
    "api_bp",
    "clear_auth_cookie",
    "detect_lan_addresses",
    "is_container",
    "is_wsl",
    "page_bp",
    "pair_url",
    "pairing_candidates",
    "qr_data_uri",
    "set_auth_cookie",
]
