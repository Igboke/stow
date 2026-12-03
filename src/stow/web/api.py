from __future__ import annotations

from typing import cast

from flask import Blueprint, Response, current_app, jsonify, request
from pydantic import ValidationError

from stow import __version__
from stow.domain.errors import BadRequest
from stow.ports.downloader import Downloader
from stow.services.resolve import ResolveService
from stow.web.schemas import ResolveRequest
from stow.web.serializers import serialize_media

bp = Blueprint("api", __name__, url_prefix="/api")


def _downloader() -> Downloader:
    return cast(Downloader, current_app.extensions["stow_downloader"])


@bp.get("/health")
def health() -> Response:
    downloader = _downloader()
    ffmpeg = downloader.ffmpeg_available()
    worker = bool(current_app.extensions.get("stow_worker_running", False))
    return jsonify(
        {
            "status": "ok" if ffmpeg else "degraded",
            "app": "stow",
            "version": __version__,
            "ytdlp": downloader.version(),
            "ffmpeg": ffmpeg,
            "worker": worker,
        }
    )


@bp.post("/resolve")
def resolve() -> Response:
    raw = request.get_json(silent=True)
    if raw is None:
        raise BadRequest("Send a JSON object.", hint='Expected {"url": "...", "mode": "auto"}.')
    try:
        payload = ResolveRequest.model_validate(raw)
    except ValidationError as exc:
        raise BadRequest(
            "Check the link and try again.",
            hint='Send {"url": "...", "mode": "auto|video|playlist"}.',
        ) from exc

    media = ResolveService(_downloader()).resolve(payload.url, payload.mode)
    return jsonify(serialize_media(media))
