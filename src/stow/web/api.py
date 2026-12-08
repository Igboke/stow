from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import cast

from flask import Blueprint, Response, current_app, jsonify, request, send_file
from flask.typing import ResponseReturnValue
from pydantic import ValidationError

from stow import __version__
from stow.config import Config, is_loopback
from stow.domain.enums import JobStatus
from stow.domain.errors import (
    BadRequest,
    DiskFull,
    InvalidPath,
    LocalOnly,
    NotFound,
    WorkerUnavailable,
)
from stow.domain.limits import MIN_FREE_BYTES
from stow.domain.models import DownloadOptions
from stow.infra.repositories import SqliteFileRepository
from stow.ports.downloader import Downloader
from stow.ports.files import FileStore
from stow.services.jobs import JobService
from stow.services.resolve import ResolveService
from stow.services.settings import MAX_COOKIE_BYTES, SettingsService
from stow.services.updates import check_updates
from stow.web.schemas import (
    CreateJobRequest,
    JobListQuery,
    ResolveRequest,
    UpdateSettingsRequest,
)
from stow.web.serializers import serialize_file, serialize_job, serialize_media

log = logging.getLogger(__name__)

bp = Blueprint("api", __name__, url_prefix="/api")


def _downloader() -> Downloader:
    return cast(Downloader, current_app.extensions["stow_downloader"])


def _jobs() -> JobService:
    return cast(JobService, current_app.extensions["stow_jobs"])


def _config() -> Config:
    return cast(Config, current_app.extensions["stow_config"])


def _settings_service() -> SettingsService:
    return cast(SettingsService, current_app.extensions["stow_settings"])


def _remote_is_local() -> bool:
    remote = request.remote_addr
    return True if remote is None else is_loopback(remote)


def _require_local_settings() -> None:
    if not _remote_is_local():
        raise LocalOnly()


def _file_repository() -> SqliteFileRepository:
    return cast(SqliteFileRepository, current_app.extensions["stow_file_repository"])


def _file_store() -> FileStore:
    return cast(FileStore, current_app.extensions["stow_file_store"])


def _require_worker() -> None:
    if not _config().worker_enabled:
        raise WorkerUnavailable()


def _validation_error(message: str, hint: str) -> BadRequest:
    return BadRequest(message, hint=hint)


@bp.get("/health")
def health() -> Response:
    downloader = _downloader()
    ffmpeg = downloader.ffmpeg_available()
    worker_service = current_app.extensions.get("stow_worker")
    worker = bool(worker_service and worker_service.is_running())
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


def _settings_payload() -> dict[str, object]:
    config = _config()
    settings_service = _settings_service()
    store = _file_store()
    usage = shutil.disk_usage(store.root)
    worker_service = current_app.extensions.get("stow_worker")
    return {
        "version": __version__,
        "ytdlp": _downloader().version(),
        "ffmpeg": _downloader().ffmpeg_available(),
        "worker": bool(worker_service and worker_service.is_running()),
        "max_jobs": config.max_jobs,
        "allow_any_url": settings_service.allow_any_url,
        "local": _remote_is_local(),
        "cookies": settings_service.cookies_status(),
        "data_dir": str(config.data_dir),
        "downloads_dir": str(store.root),
        "disk": {
            "free_bytes": int(usage.free),
            "total_bytes": int(usage.total),
        },
    }


@bp.get("/settings")
def settings() -> Response:
    return jsonify(_settings_payload())


@bp.patch("/settings")
def update_settings() -> Response:
    _require_local_settings()
    raw = request.get_json(silent=True)
    if raw is None:
        raise BadRequest(
            "Send a JSON object.",
            hint='Expected {"allow_any_url": true}.',
        )
    try:
        payload = UpdateSettingsRequest.model_validate(raw)
    except ValidationError as exc:
        raise BadRequest(
            "Check the setting and try again.",
            hint='Send {"allow_any_url": true|false}.',
        ) from exc
    _settings_service().set_allow_any_url(payload.allow_any_url)
    return jsonify(_settings_payload())


@bp.post("/settings/cookies")
def import_cookies() -> ResponseReturnValue:
    _require_local_settings()
    upload = request.files.get("file")
    if upload is None:
        raise BadRequest(
            "Choose a cookies.txt file.",
            hint="Export a Netscape cookies.txt from your browser and select it here.",
        )
    raw = upload.read(MAX_COOKIE_BYTES + 1)
    cookies = _settings_service().import_cookies(raw)
    return jsonify({"cookies": cookies}), 201


@bp.delete("/settings/cookies")
def delete_cookies() -> Response:
    _require_local_settings()
    _settings_service().remove_cookies()
    return Response(status=204)


@bp.get("/updates")
def updates() -> Response:
    """On-demand release check. Makes no background or telemetry calls."""
    return jsonify(check_updates(_downloader().version()))


@bp.get("/library")
def library() -> Response:
    store = _file_store()
    repository = _file_repository()
    files: list[dict[str, object]] = []
    total_size = 0
    for record in repository.list_files(limit=500):
        try:
            path = store.safe_path(record.relative_path)
        except InvalidPath:
            log.warning("event=library.invalid_path file_id=%s", record.id)
            continue
        if not path.is_file():
            log.warning("event=library.missing_file file_id=%s", record.id)
            continue
        files.append(serialize_file(record))
        total_size += record.size
    return jsonify(
        {
            "files": files,
            "total_size": total_size,
            "free_space": store.free_space(),
        }
    )


@bp.get("/library/<file_id>/file")
def library_file(file_id: str) -> Response:
    record = _file_repository().get(file_id)
    if record is None:
        raise NotFound("That file doesn't exist.")
    path: Path = _file_store().safe_path(record.relative_path)
    if not path.is_file():
        raise NotFound("That file has been moved or deleted.")
    return send_file(
        path,
        mimetype=record.mime,
        as_attachment=True,
        download_name=record.filename,
        conditional=True,
    )


@bp.delete("/library/<file_id>")
def delete_library_file(file_id: str) -> ResponseReturnValue:
    repository = _file_repository()
    record = repository.get(file_id)
    if record is None:
        raise NotFound("That file doesn't exist.")
    _file_store().delete(record)
    repository.delete(file_id)
    return Response(status=204)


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

    media = ResolveService(
        _downloader(),
        allow_any_url=lambda: _settings_service().allow_any_url,
    ).resolve(payload.url, payload.mode)
    return jsonify(serialize_media(media))


@bp.post("/jobs")
def create_job() -> ResponseReturnValue:
    _require_worker()
    if _file_store().free_space() < MIN_FREE_BYTES:
        raise DiskFull()
    raw = request.get_json(silent=True)
    if raw is None:
        raise BadRequest(
            "Send a JSON object.",
            hint='Expected {"url": "...", "kind": "video", "quality": "best"}.',
        )
    try:
        payload = CreateJobRequest.model_validate(raw)
    except ValidationError as exc:
        raise _validation_error(
            "Check the download details and try again.",
            'Send {"url": "...", "kind": "video|playlist", "quality": '
            '"best|1080|720|480|audio|custom"}.',
        ) from exc

    job = _jobs().create(
        url=payload.url,
        kind=payload.kind,
        quality=payload.quality,
        title=payload.title,
        custom_format=payload.custom_format,
        playlist_items=payload.playlist_items,
        options=DownloadOptions(**payload.options.model_dump()),
    )
    return jsonify({"job": serialize_job(job)}), 202


@bp.get("/jobs")
def list_jobs() -> ResponseReturnValue:
    try:
        query = JobListQuery.model_validate(request.args.to_dict())
    except ValidationError as exc:
        raise _validation_error(
            "Check the list options and try again.",
            "limit must be between 1 and 200; status must be a job status or active.",
        ) from exc

    statuses: tuple[JobStatus, ...] | None
    if query.status in (None, "", "all"):
        statuses = None
    elif query.status == "active":
        statuses = (JobStatus.QUEUED, JobStatus.RUNNING)
    else:
        try:
            statuses = (JobStatus(query.status),)
        except ValueError as exc:
            raise _validation_error(
                "That job status isn't valid.",
                "Use active, queued, running, completed, failed, or cancelled.",
            ) from exc

    jobs = _jobs().list(limit=query.limit, statuses=statuses)
    counts = _jobs().counts()
    return jsonify(
        {
            "jobs": [serialize_job(job) for job in jobs],
            "active": counts[JobStatus.QUEUED] + counts[JobStatus.RUNNING],
            "queued": counts[JobStatus.QUEUED],
        }
    )


@bp.get("/jobs/<job_id>")
def get_job(job_id: str) -> Response:
    return jsonify({"job": serialize_job(_jobs().get(job_id))})


@bp.post("/jobs/<job_id>/cancel")
def cancel_job(job_id: str) -> ResponseReturnValue:
    _require_worker()
    return jsonify({"job": serialize_job(_jobs().cancel(job_id))}), 202


@bp.post("/jobs/<job_id>/retry")
def retry_job(job_id: str) -> ResponseReturnValue:
    _require_worker()
    return jsonify({"job": serialize_job(_jobs().retry(job_id))}), 202


@bp.delete("/jobs/<job_id>")
def delete_job(job_id: str) -> ResponseReturnValue:
    _jobs().delete(job_id)
    return Response(status=204)
