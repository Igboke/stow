from __future__ import annotations

import hmac
from typing import cast

from flask import Flask, Response, request

from stow.config import Config
from stow.domain.errors import Unauthorized
from stow.web.pairing import COOKIE_NAME


def install_token_guard(app: Flask) -> None:
    """Require the access token for API routes when one is configured.

    ``GET /api/health`` stays public so container health checks and the
    first-run page can probe the app before the user enters a token.
    """

    @app.before_request
    def _check_token() -> Response | None:
        config = cast(Config, app.extensions["stow_config"])
        if config.token is None:
            return None
        if not request.path.startswith("/api/") or request.path == "/api/health":
            return None

        supplied = (
            request.headers.get("X-Stow-Token")
            or request.args.get("token")
            or request.cookies.get(COOKIE_NAME)
            or ""
        )
        if not hmac.compare_digest(supplied.encode("utf-8"), config.token.encode("utf-8")):
            raise Unauthorized()
        return None
